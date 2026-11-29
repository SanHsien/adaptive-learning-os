"""Close the real browser while local OCR recognition is active.

Uses synthetic image data and verifies that every Chrome process reported by
the browser exits after Playwright closes the browser.
"""
import ctypes
import json
import os
import time

from playwright.sync_api import sync_playwright

from browser_smoke import local_server


def wait_for_process_exit(pid, timeout_ms=15000):
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    kernel.WaitForSingleObject.restype = ctypes.c_uint32
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
    if not handle:
        error = ctypes.get_last_error()
        if error == 87:  # The process no longer exists.
            return
        raise OSError(error, f"OpenProcess({pid}) failed")
    try:
        result = kernel.WaitForSingleObject(handle, timeout_ms)
        if result != 0:
            raise AssertionError(f"Chrome process {pid} did not exit, wait result={result}")
    finally:
        kernel.CloseHandle(handle)


def run():
    if os.name != "nt":
        raise RuntimeError("This process-exit smoke currently requires Windows")

    with local_server() as origin, sync_playwright() as playwright:
        executable = os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE")
        options = {"executable_path": executable} if executable else {"channel": "chrome"}
        browser = playwright.chromium.launch(**options, headless=True, timeout=20000)
        page = browser.new_page()
        page.goto(origin, wait_until="domcontentloaded")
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
            Tesseract.createWorker = async (...args) => {
                const worker = await createWorker(...args);
                const recognize = worker.recognize.bind(worker);
                worker.recognize = (...params) => {
                    window.ocrRecognitionStarted = true;
                    return recognize(...params);
                };
                return worker;
            };
            window.ocrPromise = recognizeImage(window.ocrImage).catch(error => error.name);
        }""")
        page.wait_for_function("window.ocrRecognitionStarted", timeout=60000)
        worker_targets = [target for target in targets.send("Target.getTargets")["targetInfos"]
                          if target["type"] == "worker"]
        assert worker_targets, "OCR recognition started without a live worker target"
        process_info = browser.new_browser_cdp_session().send("SystemInfo.getProcessInfo")["processInfo"]
        pids = sorted({item["id"] for item in process_info})
        assert pids, "Chrome did not report any operating-system processes"
        print(json.dumps({"phase": "ocr_active", "browser": browser.version,
                          "worker_targets": len(worker_targets), "processes": process_info},
                         ensure_ascii=False), flush=True)

        started = time.monotonic()
        browser.close()
        close_seconds = round(time.monotonic() - started, 3)
        for pid in pids:
            wait_for_process_exit(pid)
        print(json.dumps({"result": "PASS", "ocr_was_active": True,
                          "chrome_pids": pids, "all_chrome_processes_exited": True,
                          "browser_close_seconds": close_seconds}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    run()
