"""Repeated 20-page synthetic scanned PDF import with sampled browser memory."""
import argparse
import io
import json
import os
import re
import time

from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright
from browser_smoke import local_server, create_learner, create_subject
from browser_ocr_resource_smoke import process_memory
from real_whisper_resource_smoke import (
    descendant_pids, retain_process_handles, wait_for_process_exits, close_process_handles,
)


def fixture():
    pages = []
    font = ImageFont.truetype('C:/Windows/Fonts/msjh.ttc', 160)
    try:
        for number in range(1, 21):
            page = Image.new('RGB', (2480, 3508), 'white')
            ImageDraw.Draw(page).text((100, 120), f'學習中文 第{number}頁', font=font, fill='black')
            pages.append(page)
        output = io.BytesIO()
        pages[0].save(output, format='PDF', save_all=True, append_images=pages[1:], resolution=150, quality=55)
        return output.getvalue()
    finally:
        for page in pages:
            page.close()


def run(rounds, engine='chromium'):
    payload = fixture()
    with local_server() as origin, sync_playwright() as playwright:
        baseline = set(descendant_pids(os.getpid()))
        options = {}
        if engine == 'chromium':
            executable = os.environ.get('PLAYWRIGHT_CHROMIUM_EXECUTABLE')
            options = {'executable_path': executable} if executable else {'channel': 'chrome'}
        browser = getattr(playwright, engine).launch(**options, headless=True, timeout=20000)
        handles = {}
        try:
            context = browser.new_context()
            page = context.new_page()
            external = []
            page.on('request', lambda request: external.append(request.url)
                    if not request.url.startswith((origin + '/', 'blob:', 'data:')) else None)
            page.goto(origin, wait_until='domcontentloaded')
            create_learner(page, 'Synthetic OCR learner')
            create_subject(page, 'Synthetic PDF subject', 'Initial material', 'Synthetic question')
            targets = browser.new_browser_cdp_session() if engine == 'chromium' else None
            cdp = context.new_cdp_session(page) if targets else None
            created_workers = set()
            closed_workers = set()
            if targets:
                targets.on('Target.targetCreated', lambda event: created_workers.add(event['targetInfo']['targetId'])
                           if event['targetInfo']['type'] == 'worker' else None)
                targets.on('Target.targetDestroyed', lambda event: closed_workers.add(event['targetId']))
                targets.send('Target.setDiscoverTargets', {'discover': True})
            else:
                def observe_worker(worker):
                    created_workers.add(worker)
                    worker.on('close', lambda closed: closed_workers.add(closed))
                page.on('worker', observe_worker)

            def worker_count():
                if targets:
                    return sum(t['type'] == 'worker' for t in targets.send('Target.getTargets')['targetInfos'])
                return len(page.workers)

            assert worker_count() == 0

            def sample():
                pids = set(descendant_pids(os.getpid())) - baseline
                retain_process_handles(pids, handles)
                processes = (targets.send('SystemInfo.getProcessInfo')['processInfo'] if targets
                             else [{'id': pid, 'type': 'descendant'} for pid in sorted(pids)])
                return process_memory(processes)
            for index in range(rounds):
                prior_workers = set(created_workers)
                name = f'large-scan-{index + 1}.pdf'
                started = time.monotonic()
                page.locator('#materialFile').set_input_files({'name': name, 'mimeType': 'application/pdf', 'buffer': payload})
                deadline = started + 120
                peak_private = peak_working = samples = 0
                while True:
                    memory = sample()
                    peak_private = max(peak_private, memory['private_mib'])
                    peak_working = max(peak_working, memory['working_set_mib'])
                    samples += 1
                    if page.locator('#materialOrigin').inner_text().startswith('待確認檔案：' + name):
                        break
                    assert time.monotonic() < deadline, page.locator('#message').inner_text()
                    page.wait_for_timeout(150)
                material = page.locator('#material').input_value()
                parts = re.split(r'【第 (\d+) 頁】', material)
                assert parts[1::2] == [str(n) for n in range(1, 21)], parts[1::2]
                assert all(part.strip() for part in parts[2::2])
                page.locator('#materialForm button').click()
                page.wait_for_function("name => document.querySelector('#materialOrigin').textContent.startsWith('來源：' + name)", arg=name)
                worker_deadline = time.monotonic() + 10
                while (worker_count() or len(created_workers - prior_workers) < 20
                       or not (created_workers - prior_workers) <= closed_workers):
                    assert time.monotonic() < worker_deadline, 'PDF worker lifecycle incomplete'
                    page.wait_for_timeout(100)
                round_workers = created_workers - prior_workers
                assert not external, external[:5]
                if cdp:
                    cdp.send('HeapProfiler.collectGarbage')
                else:
                    page.wait_for_timeout(1000)
                phase = 'post_gc' if cdp else 'post_wait'
                print(json.dumps({'round': index + 1, 'seconds': round(time.monotonic() - started, 2), 'samples': samples, 'created_workers': len(round_workers), 'closed_workers': len(round_workers & closed_workers), 'live_workers': worker_count(), 'sampled_peak_private_mib': peak_private, 'sampled_peak_working_mib': peak_working, phase: sample()}), flush=True)
            context.close()
            version = browser.version
        finally:
            try:
                browser.close()
                wait_for_process_exits(handles)
            finally:
                close_process_handles(handles)
        print(json.dumps({'result': 'PASS', 'rounds': rounds, 'bytes': len(payload), 'browser': version, 'engine': engine, 'sampled_exit_handles': len(handles), 'worker_targets_verified': True, 'worker_observation': 'cdp' if targets else 'playwright', 'created_workers': len(created_workers), 'closed_workers': len(created_workers & closed_workers)}), flush=True)
        print('Browser closed', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rounds', type=int, default=10, choices=range(1, 101))
    parser.add_argument('--engine', choices=('chromium', 'firefox', 'webkit'), default='chromium')
    args = parser.parse_args()
    run(args.rounds, args.engine)
