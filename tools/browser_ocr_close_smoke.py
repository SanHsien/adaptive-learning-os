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


if os.name == "nt":
    import _winapi
    import subprocess
    from real_whisper_resource_smoke import (
        close_process_handles, descendant_pids, retain_process_handles, wait_for_process_exits,
    )

    def process_exited(handle, timeout_ms=0):
        return _winapi.WaitForSingleObject(handle, timeout_ms) == _winapi.WAIT_OBJECT_0

    def terminate_root(pid, handle):
        termination_handle = _winapi.OpenProcess(0x00100001, False, pid)
        try:
            assert not process_exited(handle)
            _winapi.TerminateProcess(termination_handle, 1)
        finally:
            _winapi.CloseHandle(termination_handle)

    def windows_engine_root(engine, live, handles):
        # Query only the retained, newly launched process identities.
        predicate = " OR ".join(f"ProcessId = {pid}" for pid in live)
        command = (
            f"Get-CimInstance Win32_Process -Filter '{predicate}' -ErrorAction Stop | "
            "Select-Object ProcessId,ParentProcessId,Name,CommandLine | "
            "ConvertTo-Json -Compress"
        )
        output = subprocess.check_output(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
            text=True, timeout=15,
        )
        rows = json.loads(output)
        if isinstance(rows, dict):
            rows = [rows]
        assert {row["ProcessId"] for row in rows} == set(live)
        assert all(not process_exited(handles[pid]) for pid in live)
        by_pid = {row["ProcessId"]: row for row in rows}
        roots = []
        for row in rows:
            pid = row["ProcessId"]
            name = row["Name"].lower()
            children = [child for child in rows if child["ParentProcessId"] == pid]
            if engine == "firefox":
                parent = by_pid.get(row["ParentProcessId"], {})
                args = (row["CommandLine"] or "").lower()
                if (name == "firefox.exe" and parent.get("Name", "").lower() == name
                        and "-juggler-pipe" in args and "-contentproc" not in args
                        and any(child["Name"].lower() == name and
                                "-contentproc" in (child["CommandLine"] or "").lower()
                                for child in children)):
                    roots.append(pid)
            elif engine == "webkit":
                names = {child["Name"].lower() for child in children}
                if name == "playwright.exe" and {
                    "webkitnetworkprocess.exe", "webkitgpuprocess.exe", "webkitwebprocess.exe"
                } <= names:
                    roots.append(pid)
        assert len(roots) == 1, f"Expected exactly one owned Windows {engine} engine"
        root = roots[0]
        tree = set(descendant_pids(root))
        assert all(pid in tree or root in descendant_pids(pid) for pid in live), (
            "Sampled process outside browser launch ancestry")
        print(json.dumps({"phase": "terminate_root", "pid": root,
                          "image": by_pid[root]["Name"], "role": "browser_engine"}), flush=True)
        return roots
else:
    import select
    import signal
    import sys
    from pathlib import Path

    def process_details(pid):
        entry = Path('/proc') / str(pid)
        details = {"pid": pid}
        try:
            stat = (entry / 'stat').read_text()
            comm, fields = stat.split('(', 1)[1].rsplit(')', 1)
            state, parent = fields.split()[:2]
            details.update(comm=comm, state=state, ppid=int(parent))
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            return details
        try:
            details['exe'] = (entry / 'exe').readlink().name
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            pass
        return details

    def descendant_pids(root_pid):
        children = {}
        for entry in Path('/proc').iterdir():
            if not entry.name.isdecimal():
                continue
            try:
                fields = (entry / 'stat').read_text().rsplit(')', 1)[1].split()
                children.setdefault(int(fields[1]), []).append(int(entry.name))
            except (FileNotFoundError, ProcessLookupError, PermissionError):
                continue
        found = [root_pid]
        for pid in found:
            found.extend(child for child in children.get(pid, ()) if child not in found)
        return found

    def retain_process_handles(pids, handles):
        for pid in pids:
            if pid not in handles:
                try:
                    handles[pid] = os.pidfd_open(pid)
                except ProcessLookupError:
                    continue

    def process_exited(handle, timeout_ms=0):
        poller = select.poll()
        poller.register(handle, select.POLLIN)
        return bool(poller.poll(timeout_ms))

    def wait_for_process_exits(handles):
        for pid, handle in handles.items():
            if not process_exited(handle, 5000):
                survivors = [process_details(candidate) for candidate, identity in handles.items()
                             if not process_exited(identity)]
                print(json.dumps({"phase": "exit_timeout", "survivors": survivors}), flush=True)
                raise RuntimeError(f"Sampled process {pid} did not exit")

    def close_process_handles(handles):
        for handle in handles.values():
            os.close(handle)

    def terminate_root(pid, handle):
        assert not process_exited(handle)
        signal.pidfd_send_signal(handle, signal.SIGKILL)


def run(engine="chromium", force=False, os_terminate=False):
    if os.name != "nt" and (sys.platform != "linux" or not hasattr(os, "pidfd_open")
                            or not hasattr(signal, "pidfd_send_signal")):
        raise RuntimeError("Process-exit smoke requires Windows or Linux pidfd support")
    if force and engine != "chromium":
        raise ValueError("Forced termination requires Chromium CDP identity")

    with local_server() as origin, sync_playwright() as playwright:
        baseline = set(descendant_pids(os.getpid()))
        options = {}
        if engine == "chromium":
            executable = os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE")
            options = {"executable_path": executable} if executable else (
                {"channel": "chrome"} if os.name == "nt" else {})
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
                assert all(item["id"] in pids for item in process_info), "CDP process outside sampled launch tree"
            retain_process_handles(sorted(pids), handles)
            assert handles, "No browser process handles were retained"
            assert all(item["id"] in handles for item in process_info), "CDP process identity could not be retained"
            live = [pid for pid, handle in handles.items()
                    if not process_exited(handle)]
            assert live, "No sampled browser process was active"
            version = browser.version
            print(json.dumps({"phase": "ocr_active", "engine": engine, "browser": version,
                              "worker_targets": len(worker_targets), "processes": process_info,
                              "live_sampled_pids": live}, ensure_ascii=False), flush=True)
            if os.name != "nt":
                print(json.dumps({"phase": "sampled_process_tree",
                                  "processes": [process_details(pid) for pid in live]}), flush=True)
            assert page.evaluate("window.ocrRecognitionStarted && !window.ocrRecognitionSettled"), (
                "Recognition settled before browser close")
            started = time.monotonic()
            if force or os_terminate:
                if engine == "chromium":
                    roots = [item["id"] for item in process_info if item["type"] == "browser"]
                elif os.name == "nt":
                    roots = windows_engine_root(engine, live, handles)
                elif os.name != "nt" and engine == "webkit":
                    # The Playwright WPE launcher is a shell wrapper. Killing it
                    # alone orphans MiniBrowser and its content/network processes.
                    candidates = set(descendant_pids(os.getpid())) - baseline
                    roots = [pid for pid in live if pid in candidates
                             and process_details(pid).get("exe") == "MiniBrowser"]
                    assert len(roots) == 1, "Expected exactly one owned WebKit MiniBrowser"
                    engine_tree = set(descendant_pids(roots[0]))
                    assert all(pid in engine_tree or roots[0] in descendant_pids(pid)
                               for pid in live), "Sampled process outside WebKit launch ancestry"
                else:
                    candidates = set(descendant_pids(os.getpid())) - baseline
                    roots = [pid for pid in candidates if candidates <= set(descendant_pids(pid))]
                assert len(roots) == 1 and roots[0] in live
                assert roots[0] in set(descendant_pids(os.getpid())) - baseline
                if os_terminate:
                    root = roots[0]
                    if os.name != "nt":
                        print(json.dumps({"phase": "terminate_root", "root": process_details(root)}), flush=True)
                    terminate_root(root, handles[root])
                    assert process_exited(handles[root], 5000)
                else:
                    try:
                        targets.send("Browser.crash")
                    except Exception:
                        if not process_exited(handles[roots[0]], 5000):
                            raise
            else:
                browser.close()
            close_seconds = round(time.monotonic() - started, 3)
            wait_for_process_exits(handles)
            result = {"result": "PASS", "engine": engine, "ocr_was_active": True, "forced_crash": force, "os_termination": os_terminate,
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
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--os-terminate", action="store_true", help="Terminate the isolated browser launch root using its retained process identity")
    modes.add_argument("--force", action="store_true", help="Crash the isolated Chromium test browser via CDP")
    args = parser.parse_args()
    run(args.engine, args.force, args.os_terminate)
