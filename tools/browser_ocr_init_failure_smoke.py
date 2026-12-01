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
            retried = page.evaluate(recognize, encoded)
            assert marker in ''.join(retried.get('text', '').split()), retried
            assert_cleanup()
            print(f'PASS: Chrome {browser.version}; HTTP 404, retry marker, zero workers and page errors', flush=True)
        finally:
            browser.close()


if __name__ == '__main__':
    run()
