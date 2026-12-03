"""Real Chrome regression: OCR initialization failure must release its worker."""
import base64
import io
import os

from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

from browser_smoke import local_server


def run():
    image = Image.new('RGB', (1000, 260), 'white')
    font = ImageFont.truetype('C:/Windows/Fonts/msjh.ttc', 115)
    marker = '\u5b78\u7fd2\u4e2d\u6587'
    ImageDraw.Draw(image).text((40, 50), marker, font=font, fill='black')
    buffer = io.BytesIO()
    image.save(buffer, format='PNG')
    encoded = base64.b64encode(buffer.getvalue()).decode('ascii')
    executable = os.environ.get('PLAYWRIGHT_CHROMIUM_EXECUTABLE')
    options = {'executable_path': executable} if executable else {'channel': 'chrome'}
    with local_server() as origin, sync_playwright() as playwright:
        browser = playwright.chromium.launch(**options, headless=True, timeout=20000)
        try:
            page = browser.new_page()
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(origin, wait_until='domcontentloaded')
            cdp = browser.new_browser_cdp_session()
            pattern = '**/chi_tra.traineddata*'
            page.route(pattern, lambda route: route.fulfill(status=404, body='synthetic missing model'))
            recognize = '''async (encoded) => {
                const {recognizeImage} = await import('/src/ocr.js');
                const image = new Blob([Uint8Array.from(atob(encoded), c => c.charCodeAt(0))], {type: 'image/png'});
                let timer;
                try {
                    return await Promise.race([
                        recognizeImage(image).then(text => ({text}), error => ({error: String(error)})),
                        new Promise(resolve => { timer = setTimeout(() => resolve({timeout: true}), 20000); })
                    ]);
                } finally { clearTimeout(timer); }
            }'''

            def assert_cleanup():
                page.wait_for_timeout(500)
                workers = [target for target in cdp.send('Target.getTargets')['targetInfos'] if target['type'] == 'worker']
                assert not workers, workers
                assert not errors, errors

            failed = page.evaluate(recognize, encoded)
            assert '404' in failed.get('error', ''), failed
            assert_cleanup()
            page.unroute(pattern)
            # Hold the model response until the worker is cancelled or times out.
            page.route(pattern, lambda route: None)
            stalled = """async (mode) => {
                const controller = new AbortController();
                const options = {
                    workerPath: new URL('/vendor/ocr/worker.min.js', location.href).href,
                    corePath: new URL('/vendor/ocr/core/', location.href).href,
                    langPath: new URL('/vendor/ocr', location.href).href,
                    workerBlobURL: false,
                    errorHandler: () => {},
                    initializationSignal: controller.signal,
                    initializationTimeoutMs: mode === 'timeout' ? 1500 : 10000,
                    cacheMethod: 'none'
                };
                const started = performance.now();
                const result = Tesseract.createWorker('chi_tra', 1, options);
                if (mode === 'abort') setTimeout(() => controller.abort(), 1000);
                try {
                    const worker = await result;
                    await worker.terminate();
                    return {resolved: true};
                } catch (error) {
                    return {name: error.name, error: String(error), elapsed: performance.now() - started};
                }
            }"""
            cancelled = page.evaluate(stalled, 'abort')
            assert cancelled.get('name') == 'AbortError' and cancelled['elapsed'] < 5000, cancelled
            assert_cleanup()
            timed_out = page.evaluate(stalled, 'timeout')
            assert 'timed out' in timed_out.get('error', '') and 1400 <= timed_out['elapsed'] < 5000, timed_out
            assert_cleanup()
            page.unroute(pattern)
            print(f'PASS: initialization abort {cancelled}; timeout {timed_out}', flush=True)
            terminated = page.evaluate('''async encoded => {
                const worker = await Tesseract.createWorker('chi_tra', 1, {
                    workerPath: new URL('/vendor/ocr/worker.min.js', location.href).href,
                    corePath: new URL('/vendor/ocr/core/', location.href).href,
                    langPath: new URL('/vendor/ocr', location.href).href,
                    workerBlobURL: false, cacheMethod: 'none', errorHandler: () => {}
                });
                const native = worker.worker;
                const image = new Blob([Uint8Array.from(atob(encoded), c => c.charCodeAt(0))], {type: 'image/png'});
                let sent;
                const posted = new Promise(resolve => { sent = resolve; });
                const originalPost = native.postMessage.bind(native);
                native.postMessage = message => {
                    originalPost(message);
                    if (message.action === 'recognize') sent();
                };
                const pending = worker.recognize(image).then(
                    () => 'resolved', error => String(error)
                );
                await posted;
                await worker.terminate();
                await worker.terminate();
                let timer;
                const result = await Promise.race([pending, new Promise(resolve => {
                    timer = setTimeout(() => resolve('timeout'), 3000);
                })]);
                clearTimeout(timer);
                const later = await worker.recognize(image).then(
                    () => 'resolved', error => String(error)
                );
                return {result, later, released: worker.worker === null,
                    detached: native.onmessage === null && native.onerror === null};
            }''', encoded)
            assert 'terminated' in terminated['result'], terminated
            assert 'terminated' in terminated['later'], terminated
            assert terminated['released'] and terminated['detached'], terminated
            assert_cleanup()
            print(f'PASS: in-flight recognition and repeated termination {terminated}', flush=True)
            retried = page.evaluate(recognize, encoded)
            assert marker in ''.join(retried.get('text', '').split()), retried
            assert_cleanup()
            print(f'PASS: Chrome {browser.version}; HTTP 404, retry marker, zero workers and page errors', flush=True)
        finally:
            browser.close()


if __name__ == '__main__':
    run()
