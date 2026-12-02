"""Close the real browser while local OCR recognition is active.

Uses synthetic image data and verifies exit of sampled browser process identities
retained before Playwright closes the browser.
"""
import argparse
import json
import os
import time

from playwright.sync_api import sync_playwright

from browser_smoke import local_server


from real_whisper_resource_smoke import (
    close_process_handles, descendant_pids, retain_process_handles, wait_for_process_exits,
)


def run(engine="chromium", force=False):
    if os.name != "nt":
        raise RuntimeError("This process-exit smoke currently requires Windows")
    import _winapi
    if force and engine != "chromium":
        raise ValueError("Forced termination requires Chromium CDP identity")

    with local_server() as origin, sync_playwright() as playwright:
        baseline = set(descendant_pids(os.getpid()))
        options = {}
        if engine == "chromium":
            executable = os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE")
            options = {"executable_path": executable} if executable else {"channel": "chrome"}
        browser = getattr(playwright, engine).launch(**options, headless=True, timeout=20000)
        handles = {}
        try:
            page = browser.new_page()
            page.goto(origin, wait_until="domcontentloaded")
            targets = None
            if engine == "chromium":
                targets = browser.new_browser_cdp_session()
                targets.send("Target.setDiscoverTargets", {"discover": True})
            page.evaluate("""async () => {
                const {recognizeImage} = await import('/src/ocr.js');
                const canvas = document.createElement('canvas');
                canvas.width = 2200;
                canvas.height = 2200;
                const ctx = canvas.getContext('2d');
                ctx.fillStyle = 'white';
                ctx.fillRect(0, 0, canvas.width, canvas.height);
                ctx.fillStyle = 'black';
                ctx.font = 'bold 110px sans-serif';
                for (let row = 0; row < 18; row++) {
                    ctx.fillText('學習中文教材 OCR 關閉測試', 30, 120 + row * 115);
                }
                window.ocrImage = await new Promise(resolve => canvas.toBlob(resolve));
                const createWorker = Tesseract.createWorker;
                window.ocrRecognitionStarted = false;
                window.ocrRecognitionSettled = false;
                Tesseract.createWorker = async (...args) => {
                    const worker = await createWorker(...args);
                    const recognize = worker.recognize.bind(worker);
                    worker.recognize = (...params) => {
                        window.ocrRecognitionStarted = true;
                        return recognize(...params).finally(() => {
                            window.ocrRecognitionSettled = true;
                        });
                    };
                    return worker;
                };
                window.ocrPromise = recognizeImage(window.ocrImage).catch(error => error.name);
            }""")
            page.wait_for_function("window.ocrRecognitionStarted", timeout=60000)
            pids = set(descendant_pids(os.getpid())) - baseline
            worker_targets = []
            process_info = []
            if targets is not None:
                worker_targets = [target for target in targets.send("Target.getTargets")["targetInfos"]
                                  if target["type"] == "worker"]
                assert worker_targets, "OCR recognition started without a live worker target"
                process_info = targets.send("SystemInfo.getProcessInfo")["processInfo"]
                pids.update(item["id"] for item in process_info)
            retain_process_handles(sorted(pids), handles)
            assert handles, "No browser process handles were retained"
            live = [pid for pid, handle in handles.items()
                    if _winapi.WaitForSingleObject(handle, 0) == _winapi.WAIT_TIMEOUT]
            assert live, "No sampled browser process was active"
            version = browser.version
            print(json.dumps({"phase": "ocr_active", "engine": engine, "browser": version,
                              "worker_targets": len(worker_targets), "processes": process_info,
                              "live_sampled_pids": live}, ensure_ascii=False), flush=True)
            assert page.evaluate("window.ocrRecognitionStarted && !window.ocrRecognitionSettled"), (
                "Recognition settled before browser close")
            started = time.monotonic()
            if force:
                roots = [item["id"] for item in process_info if item["type"] == "browser"]
                assert len(roots) == 1 and roots[0] in live
                assert roots[0] in set(descendant_pids(os.getpid())) - baseline
                try:
                    targets.send("Browser.crash")
                except Exception:
                    if _winapi.WaitForSingleObject(handles[roots[0]], 5000) != _winapi.WAIT_OBJECT_0:
                        raise
            else:
                browser.close()
            close_seconds = round(time.monotonic() - started, 3)
            wait_for_process_exits(handles)
            result = {"result": "PASS", "engine": engine, "ocr_was_active": True, "forced_crash": force,
                      "sampled_pids": sorted(handles), "all_sampled_processes_exited": True,
                      "browser_close_seconds": close_seconds,
                      "close_and_exit_seconds": round(time.monotonic() - started, 3)}
            if engine == "chromium":
                result.update(chrome_pids=sorted(item["id"] for item in process_info),
                              all_chrome_processes_exited=True)
            print(json.dumps(result, ensure_ascii=False), flush=True)
        finally:
            try:
                if browser.is_connected():
                    browser.close()
            finally:
                close_process_handles(handles)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", choices=("chromium", "firefox", "webkit"), default="chromium")
    parser.add_argument("--force", action="store_true", help="Crash the isolated Chromium test browser via CDP")
    args = parser.parse_args()
    run(args.engine, args.force)
