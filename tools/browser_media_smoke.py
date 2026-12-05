"""Exercise actual media playback and preview cleanup with synthetic fixtures."""

import argparse
import json
import subprocess
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

from browser_smoke import create_learner, local_server, select_subject


FORMATS = (
    ('wav', 'audio/wav', ['-c:a', 'pcm_s16le']),
    ('mp3', 'audio/mpeg', ['-c:a', 'libmp3lame']),
    ('m4a', 'audio/mp4', ['-c:a', 'aac']),
    ('mp4', 'video/mp4', ['-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac']),
    ('webm', 'video/webm', ['-c:v', 'libvpx', '-c:a', 'libopus']),
)


def generate_fixture(directory, extension, mime, codecs):
    path = directory / f'synthetic.{extension}'
    command = ['ffmpeg', '-nostdin', '-v', 'error', '-f', 'lavfi', '-i',
               'sine=frequency=440:sample_rate=44100:duration=2']
    if mime.startswith('video/'):
        command += ['-f', 'lavfi', '-i', 'color=c=blue:s=160x120:r=15:d=2']
    subprocess.run(command + codecs + ['-t', '2', str(path)], check=True, timeout=30)
    return path



def diagnose_mp3(browser, fixture):
    """Compare native audio and video playback with identical MP3 bytes."""
    import base64

    encoded = base64.b64encode(fixture.read_bytes()).decode('ascii')
    for tag in ('audio', 'video'):
        context = browser.new_context()
        try:
            page = context.new_page()
            result = page.evaluate("""async ({tag, encoded}) => {
                const media = document.createElement(tag);
                const events = [];
                for (const name of ['loadedmetadata', 'canplay', 'playing', 'waiting', 'stalled', 'pause', 'ended', 'error']) {
                    media.addEventListener(name, () => events.push(name));
                }
                const bytes = Uint8Array.from(atob(encoded), c => c.charCodeAt(0));
                const url = URL.createObjectURL(new Blob([bytes], {type: 'audio/mpeg'}));
                media.muted = true;
                media.controls = true;
                document.body.append(media);
                media.src = url;
                let exception = null;
                try {
                    await Promise.race([media.play(), new Promise((_, reject) => setTimeout(() => reject(new Error('play timeout')), 5000))]);
                    const until = performance.now() + 5000;
                    while (media.currentTime < 0.28 && !media.error && performance.now() < until) {
                        await new Promise(resolve => setTimeout(resolve, 50));
                    }
                } catch (error) {
                    exception = String(error);
                }
                const result = {tag, events: [...events], time: media.currentTime,
                    error: media.error?.code ?? null, exception, paused: media.paused,
                    readyState: media.readyState, networkState: media.networkState,
                    duration: Number.isFinite(media.duration) ? media.duration : null,
                    canPlayType: media.canPlayType('audio/mpeg')};
                media.pause();
                media.removeAttribute('src');
                media.load();
                media.remove();
                URL.revokeObjectURL(url);
                return result;
            }""", {'tag': tag, 'encoded': encoded})
            print(json.dumps({'mp3_diagnostic': result}), flush=True)
        finally:
            context.close()


def run(engine):
    results = []
    with tempfile.TemporaryDirectory() as directory, local_server() as origin, sync_playwright() as playwright:
        browser = getattr(playwright, engine).launch(headless=True, timeout=20000)
        try:
            page = browser.new_page()
            page.set_default_timeout(10000)
            page.goto(origin, wait_until='domcontentloaded')
            create_learner(page, 'Media smoke')
            for subject in ('Media A', 'Media B'):
                page.locator('#subjectName').fill(subject)
                page.locator('#addSubject button').click()
                select_subject(page, subject)
            for extension, mime, codecs in FORMATS:
                select_subject(page, 'Media A')
                fixture = generate_fixture(Path(directory), extension, mime, codecs)
                page.locator('#materialFile').set_input_files(str(fixture))
                page.wait_for_function("() => !document.querySelector('#mediaPanel').hidden && document.querySelector('#mediaPreview').src.startsWith('blob:')")
                preview = page.locator('#mediaPreview')
                expected_tag = 'AUDIO' if mime.startswith('audio/') else 'VIDEO'
                assert preview.evaluate('(media) => media.tagName') == expected_tag
                assert preview.get_attribute('aria-label') == fixture.name
                assert preview.evaluate('(media) => media.controls')
                url = preview.get_attribute('src')
                result = preview.evaluate("""async media => {
                    media.muted = true;
                    try {
                        await Promise.race([media.play(), new Promise((_, reject) => setTimeout(() => reject(new Error('play timeout')), 5000))]);
                        const until = performance.now() + 5000;
                        while (media.currentTime < 0.28 && !media.error && performance.now() < until) {
                            await new Promise(resolve => setTimeout(resolve, 50));
                        }
                        return {time: media.currentTime, error: media.error?.code ?? null};
                    } catch (error) {
                        return {time: media.currentTime, error: media.error?.code ?? null, exception: String(error)};
                    }
                }""")
                played = result['time'] >= 0.28 and result['error'] is None and 'exception' not in result
                if result['error'] is not None:
                    page.locator('#mediaPreviewError').wait_for(state='visible')
                select_subject(page, 'Media B')
                page.wait_for_function("() => document.querySelector('#mediaPanel').hidden && !document.querySelector('#mediaPreview').hasAttribute('src') && document.querySelector('#mediaPreviewError').hidden")
                assert page.evaluate("async url => { try { await fetch(url); return false; } catch { return true; } }", url), 'preview URL survived subject switch'
                record = {'format': extension, 'played': played, 'cleanup': True, **result}
                results.append(record)
                print(json.dumps(record), flush=True)
                if extension == 'mp3' and not played:
                    diagnose_mp3(browser, fixture)
            print(json.dumps({'engine': engine, 'version': browser.version, 'played': sum(item['played'] for item in results), 'total': len(results)}), flush=True)
        finally:
            browser.close()
    assert all(item['played'] for item in results), 'one or more formats failed actual playback'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--engine', choices=('chromium', 'firefox', 'webkit'), default='webkit')
    run(parser.parse_args().engine)
