"""Native Safari playback acceptance using the same synthetic media fixtures."""
import json
import base64
import tempfile
from pathlib import Path

from selenium import webdriver
from selenium.common.exceptions import StaleElementReferenceException, TimeoutException
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import Select, WebDriverWait

from browser_media_smoke import FORMATS, generate_fixture
from browser_smoke import local_server


def run():
    results = []
    # Keep fixtures in the user's home directory, outside macOS private temporary paths.
    with tempfile.TemporaryDirectory(dir=Path.home(), prefix='adaptive-safari-') as directory, local_server() as origin:
        directory_path = Path(directory)
        # Safari WebDriver requires uploaded files to be world-readable. The
        # TemporaryDirectory default is 0700, which also blocks traversal to
        # otherwise-readable fixtures from Safari's sandboxed process.
        directory_path.chmod(0o755)
        driver = webdriver.Safari()
        try:
            print(json.dumps({'browser': driver.capabilities.get('browserName'),
                              'version': driver.capabilities.get('browserVersion')}), flush=True)
            driver.set_script_timeout(15)
            wait = WebDriverWait(driver, 10)
            driver.get(origin)

            def element(selector):
                return driver.find_element(By.CSS_SELECTOR, selector)

            def select_option(selector, name):
                def attempt(_):
                    # The app replaces option nodes during asynchronous context refresh.
                    if not driver.execute_script(
                        "return Array.from(document.querySelector(arguments[0]).options)"
                        ".some(option => option.textContent === arguments[1]);", selector, name
                    ):
                        return False
                    try:
                        Select(element(selector)).select_by_visible_text(name)
                    except StaleElementReferenceException:
                        return False
                    return driver.execute_script(
                        "return document.querySelector(arguments[0]).selectedOptions[0]?.textContent === arguments[1];",
                        selector, name
                    )
                wait.until(attempt)

            def select_subject(name):
                select_option('#subject', name)
                wait.until(lambda _: element('#workspace').is_displayed()
                           and element('#contextTitle').text == f'Safari smoke / {name}')

            element('#learnerName').send_keys('Safari smoke')
            element('#addLearner button').click()
            select_option('#learner', 'Safari smoke')
            wait.until(lambda _: element('#subjectName').is_enabled())
            for subject in ('Media A', 'Media B'):
                element('#subjectName').send_keys(subject)
                element('#addSubject button').click()
                select_subject(subject)

            for extension, mime, codecs in FORMATS:
                select_subject('Media A')
                fixture = generate_fixture(directory_path, extension, mime, codecs).resolve(strict=True)
                fixture.chmod(0o644)
                assert fixture.stat().st_mode & 0o004, 'Safari fixture must be world-readable'
                assert all(parent.stat().st_mode & 0o001 for parent in fixture.parents), 'Safari fixture path must be traversable'
                print(json.dumps({'format': extension, 'fixturePermissions': {
                    'directory': oct(directory_path.stat().st_mode & 0o777),
                    'file': oct(fixture.stat().st_mode & 0o777)}}), flush=True)
                driver.execute_script("""
                    window.mediaSmokeEvents = [];
                    const input = document.querySelector('#materialFile');
                    for (const type of ['input', 'change']) {
                        input.addEventListener(type, event => window.mediaSmokeEvents.push({
                            type, trusted: event.isTrusted, files: event.target.files.length
                        }), {once: true});
                    }
                """)
                element('#materialFile').send_keys(str(fixture))
                try:
                    wait.until(lambda _: driver.execute_script(
                        "return !document.querySelector('#mediaPanel').hidden && document.querySelector('#mediaPreview').src.startsWith('blob:')"))
                except TimeoutException:
                    state = driver.execute_script("""
                        const input = document.querySelector('#materialFile');
                        const media = document.querySelector('#mediaPreview');
                        return {files: Array.from(input.files, f => ({name: f.name, type: f.type, size: f.size})),
                            events: window.mediaSmokeEvents, context: document.querySelector('#contextTitle').textContent,
                            message: document.querySelector('#message')?.textContent,
                            hidden: document.querySelector('#mediaPanel').hidden,
                            tag: media.tagName, hasBlob: media.src.startsWith('blob:'), error: media.error?.code ?? null};
                    """)
                    print(json.dumps({'format': extension, 'fixtureSize': fixture.stat().st_size,
                                      'previewTimeout': state}), flush=True)
                    # Compare native File reads outside the application's validation code.
                    reads = driver.execute_async_script("""
                        const done = arguments[arguments.length - 1];
                        const file = document.querySelector('#materialFile').files[0];
                        if (!file) { done({missingFile: true}); return; }
                        const read = async operation => {
                            try { return {size: (await operation()).byteLength}; }
                            catch (error) { return {name: error.name, message: error.message}; }
                        };
                        const legacyRead = blob => new Promise((resolve, reject) => {
                            const reader = new FileReader();
                            reader.onload = () => resolve(reader.result);
                            reader.onerror = () => reject(reader.error);
                            reader.readAsArrayBuffer(blob);
                        });
                        Promise.all([
                            read(() => file.slice(0, 32).arrayBuffer()),
                            read(() => file.arrayBuffer()),
                            read(() => legacyRead(file.slice(0, 32))),
                            read(() => legacyRead(file))
                        ]).then(([slice, whole, readerSlice, readerWhole]) =>
                            done({slice, whole, readerSlice, readerWhole}));
                    """)
                    print(json.dumps({'format': extension, 'nativeFileReads': reads}), flush=True)
                    # Isolate WebDriver's disk-backed upload from browser File APIs.
                    # This control is diagnostic only and never substitutes for native upload.
                    control = driver.execute_async_script("""
                        const encoded = arguments[0], name = arguments[1], type = arguments[2];
                        const done = arguments[arguments.length - 1];
                        (async () => {
                            try {
                                const bytes = Uint8Array.from(atob(encoded), ch => ch.charCodeAt(0));
                                const file = new File([bytes], name, {type});
                                const whole = await file.arrayBuffer();
                                const slice = await file.slice(0, 32).arrayBuffer();
                                done({size: file.size, whole: whole.byteLength, slice: slice.byteLength});
                            } catch (error) {
                                done({name: error.name, message: error.message});
                            }
                        })();
                    """, base64.b64encode(fixture.read_bytes()).decode('ascii'), fixture.name, mime)
                    print(json.dumps({'format': extension, 'inMemoryFileControl': control}), flush=True)
                    raise
                preview = element('#mediaPreview')
                assert preview.tag_name == ('audio' if mime.startswith('audio/') else 'video')
                assert preview.get_attribute('aria-label') == fixture.name
                assert preview.get_property('controls')
                url = preview.get_property('src')
                result = driver.execute_async_script("""
                    const media = arguments[0], done = arguments[arguments.length - 1];
                    media.muted = true;
                    (async () => {
                        try {
                            await Promise.race([media.play(), new Promise((_, reject) =>
                                setTimeout(() => reject(new Error('play timeout')), 5000))]);
                            const until = performance.now() + 5000;
                            while (media.currentTime < 0.28 && !media.error && performance.now() < until)
                                await new Promise(resolve => setTimeout(resolve, 50));
                            done({time: media.currentTime, error: media.error?.code ?? null});
                        } catch (error) {
                            done({time: media.currentTime, error: media.error?.code ?? null, exception: String(error)});
                        }
                    })();
                """, preview)
                played = result['time'] >= 0.28 and result['error'] is None and 'exception' not in result
                select_subject('Media B')
                wait.until(lambda _: driver.execute_script(
                    "return document.querySelector('#mediaPanel').hidden && !document.querySelector('#mediaPreview').hasAttribute('src') && document.querySelector('#mediaPreviewError').hidden"))
                assert driver.execute_async_script("""
                    const done = arguments[arguments.length - 1];
                    fetch(arguments[0]).then(() => done(false), () => done(true));
                """, url), 'preview URL survived subject switch'
                record = {'format': extension, 'played': played, 'cleanup': True, **result}
                results.append(record)
                print(json.dumps(record), flush=True)
            print(json.dumps({'browser': driver.capabilities.get('browserName'),
                              'version': driver.capabilities.get('browserVersion'),
                              'played': sum(item['played'] for item in results),
                              'total': len(results)}), flush=True)
        finally:
            driver.quit()
    assert all(item['played'] for item in results), 'one or more formats failed actual playback'


if __name__ == '__main__':
    run()
