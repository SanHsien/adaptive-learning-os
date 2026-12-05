"""Real local OCR success/cancellation cycles and browser worker observations.

Uses synthetic images only. Run with the same browser as browser_smoke.py.
"""
import argparse
import ctypes
from ctypes import wintypes
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

from browser_smoke import local_server
from real_whisper_resource_smoke import (
    descendant_pids, retain_process_handles, wait_for_process_exits, close_process_handles,
)


def process_memory(processes):
    """Sample Windows browser processes by PID; report memory in MiB."""
    class Counters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
            (name, ctypes.c_size_t) for name in (
                "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
                "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage",
                "PagefileUsage", "PeakPagefileUsage", "PrivateUsage")]
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
    working = private = counted = 0
    details = []
    for process in processes:
        pid = process['id']
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            continue
        try:
            counters = Counters()
            counters.cb = ctypes.sizeof(counters)
            if psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
                working += counters.WorkingSetSize
                private += counters.PrivateUsage
                counted += 1
                details.append({"pid": pid, "type": process["type"],
                                "working_set_mib": round(counters.WorkingSetSize / 1048576, 2),
                                "private_mib": round(counters.PrivateUsage / 1048576, 2)})
        finally:
            kernel.CloseHandle(handle)
    assert counted, "No browser process memory samples"
    return {"working_set_mib": round(working / 1048576, 2),
            "private_mib": round(private / 1048576, 2), "processes": counted,
            "reported_processes": len(processes), "by_process": details}


def darwin_process_snapshot():
    """Snapshot PID, parent, start time and resident memory with native ps."""
    with subprocess.Popen(['/bin/ps', '-axo', 'pid=,ppid=,rss=,lstart='],
                          stdout=subprocess.PIPE, text=True,
                          env={**os.environ, 'LC_ALL': 'C'}) as process:
        try:
            output, _ = process.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate()
            raise
        if process.returncode:
            raise RuntimeError(f'ps exited with {process.returncode}')
        sampler_pid = process.pid
    rows = {}
    for line in output.splitlines():
        pid, parent, rss, started = line.split(maxsplit=3)
        if int(pid) != sampler_pid:
            rows[int(pid)] = (int(parent), int(rss), started)
    return rows


def darwin_descendants(rows, root):
    found = {root}
    while True:
        children = {pid for pid, row in rows.items() if row[0] in found} - found
        if not children:
            return found - {root}
        found.update(children)


def darwin_browser_memory(rows, processes, identities):
    details = []
    for pid, kind in sorted(processes.items()):
        if pid not in rows:
            continue
        _, rss, started = rows[pid]
        identities.add((pid, started))
        details.append({'pid': pid, 'type': kind, 'rss_mib': round(rss / 1024, 2)})
    if not details:
        raise RuntimeError('No macOS browser process memory samples')
    return {'rss_mib': round(sum(rows[item['pid']][1] for item in details) / 1024, 2),
            'rss_includes_shared_pages': True,
            'processes': len(details), 'reported_processes': len(processes),
            'by_process': details}


def wait_for_darwin_exits(identities, baseline):
    deadline = time.monotonic() + 10
    while True:
        rows = darwin_process_snapshot()
        remaining = {(pid, started) for pid, started in identities
                     if pid in rows and rows[pid][2] == started}
        new_descendants = {(pid, rows[pid][2]) for pid in darwin_descendants(rows, os.getpid())} - baseline
        if not remaining and not new_descendants:
            return
        if time.monotonic() >= deadline:
            raise RuntimeError(f'macOS browser processes remain: {sorted(remaining | new_descendants)}')
        time.sleep(0.1)


def run(cycles, engine="chromium", summary_only=False, preprocess_only=False, init_only=False,
        ready_file=None, continue_file=None):
    if bool(ready_file) != bool(continue_file):
        raise ValueError("ready-file and continue-file must be provided together")
    if ready_file and (cycles != 3 or preprocess_only or init_only):
        raise ValueError("Pressure smoke requires three full OCR cycles")
    with local_server() as origin, sync_playwright() as playwright:
        baseline_pids = set(descendant_pids(os.getpid())) if os.name == "nt" else set()
        handles = {}
        darwin = sys.platform == 'darwin'
        darwin_baseline = set()
        darwin_identities = set()
        if darwin:
            rows = darwin_process_snapshot()
            darwin_baseline = {(pid, rows[pid][2]) for pid in darwin_descendants(rows, os.getpid())}
        executable = os.environ.get('PLAYWRIGHT_CHROMIUM_EXECUTABLE')
        options = {'executable_path': executable} if executable else ({'channel': 'chrome'} if os.name == 'nt' else {})
        if engine != 'chromium':
            options = {}
        browser = getattr(playwright, engine).launch(**options, headless=True, timeout=20000)
        try:
            context = browser.new_context()
            page = context.new_page()
            external = []
            page.on('request', lambda request: external.append(request.url)
                    if not request.url.startswith((origin + '/', 'blob:', 'data:')) else None)
            page.goto(origin, wait_until='domcontentloaded')
            cdp = context.new_cdp_session(page) if engine == 'chromium' else None
            targets = browser.new_browser_cdp_session() if cdp else None
            created_workers = set()
            destroyed_targets = set()
            if targets:
                cdp.send('Performance.enable')
                targets.on('Target.targetCreated', lambda event: created_workers.add(event['targetInfo']['targetId'])
                           if event['targetInfo']['type'] == 'worker' else None)
                targets.on('Target.targetDestroyed', lambda event: destroyed_targets.add(event['targetId']))
                targets.send('Target.setDiscoverTargets', {'discover': True})
            else:
                def observe_worker(worker):
                    created_workers.add(worker)
                    worker.on('close', lambda closed: destroyed_targets.add(closed))
                page.on('worker', observe_worker)

            def memory_sample():
                if darwin:
                    rows = darwin_process_snapshot()
                    processes = {pid: 'descendant' for pid in darwin_descendants(rows, os.getpid())
                                 if (pid, rows[pid][2]) not in darwin_baseline}
                    if targets:
                        processes.update({item['id']: item['type'] for item in
                                          targets.send('SystemInfo.getProcessInfo')['processInfo']})
                    return darwin_browser_memory(rows, processes, darwin_identities)
                if os.name != 'nt':
                    return None
                pids = set(descendant_pids(os.getpid())) - baseline_pids
                retain_process_handles(pids, handles)
                processes = (targets.send('SystemInfo.getProcessInfo')['processInfo'] if targets
                             else [{'id': pid, 'type': 'descendant'} for pid in sorted(pids)])
                return process_memory(processes)

            def worker_count():
                if targets:
                    return sum(t['type'] == 'worker' for t in targets.send('Target.getTargets')['targetInfos'])
                return len(page.workers)
            page.evaluate("""async () => {
                const {recognizeImage} = await import('/src/ocr.js');
                const canvas = document.createElement('canvas');
                canvas.width = 1000; canvas.height = 300;
                const ctx = canvas.getContext('2d');
                ctx.fillStyle = 'white'; ctx.fillRect(0, 0, 1000, 300);
                ctx.fillStyle = 'black'; ctx.font = 'bold 100px sans-serif';
                ctx.fillText('學習中文', 40, 150);
                window.fixture = await new Promise(resolve => canvas.toBlob(resolve));
                const original = Tesseract.createWorker;
                window.ocrStarted = 0;
                window.pressureGateEnabled = false;
                window.releasePressureGate = null;
                Tesseract.createWorker = async (...args) => {
                    const worker = await original(...args);
                    const recognize = worker.recognize.bind(worker);
                    worker.recognize = (...params) => {
                        window.ocrStarted++;
                        const recognizeNow = () => {
                            const result = recognize(...params);
                            if (window.cancelOnRecognize) window.controller.abort();
                            return result;
                        };
                        if (!window.pressureGateEnabled) return recognizeNow();
                        return new Promise(resolve => { window.releasePressureGate = resolve; }).then(recognizeNow);
                    };
                    return worker;
                };
                window.startOCR = cancel => {
                    window.cancelOnRecognize = cancel;
                    window.controller = new AbortController();
                    window.outcome = null;
                    recognizeImage(window.fixture, window.controller.signal).then(
                        result => { window.outcome = {ok: !!result.trim()}; },
                        error => { window.outcome = {error: error.name}; }
                    );
                };
                window.preprocessOCR = async () => {
                    const previous = Tesseract.createWorker;
                    Tesseract.createWorker = () => { throw new Error('preprocess-only'); };
                    try {
                        await recognizeImage(window.fixture);
                        throw new Error('preprocessing did not reach worker initialization');
                    } catch (error) {
                        if (error.message !== 'preprocess-only') throw error;
                    } finally {
                        Tesseract.createWorker = previous;
                    }
                };
                window.initializeOCR = async () => {
                    const previous = Tesseract.createWorker;
                    Tesseract.createWorker = async (...args) => {
                        const worker = await original(...args);
                        worker.recognize = () => { throw new Error('init-only'); };
                        return worker;
                    };
                    try {
                        await recognizeImage(window.fixture);
                        throw new Error('initialization did not reach recognition');
                    } catch (error) {
                        if (error.message !== 'init-only') throw error;
                    } finally {
                        Tesseract.createWorker = previous;
                    }
                };
            }""")
            baseline = worker_count()
            print(json.dumps({"phase": "baseline", "browser_memory": memory_sample()}), flush=True)
            samples = []
            memory_samples = []
            started = time.monotonic()
            for index in range(cycles):
                for cancel in (False, True):
                    prior_workers = set(created_workers)
                    if preprocess_only:
                        page.evaluate('window.preprocessOCR()')
                        assert worker_count() == baseline, 'Unexpected worker target'
                        assert created_workers == prior_workers, 'Unexpected worker creation'
                        continue
                    if init_only:
                        page.evaluate('window.initializeOCR()')
                    else:
                        pressure_gate = bool(ready_file and index == 1 and not cancel)
                        if pressure_gate:
                            page.evaluate('window.pressureGateEnabled = true')
                        expected = page.evaluate('window.ocrStarted') + 1
                        page.evaluate('cancel => window.startOCR(cancel)', cancel)
                        page.wait_for_function('count => window.ocrStarted >= count', arg=expected, timeout=45000)
                        if pressure_gate:
                            Path(ready_file).write_text("ocr_started", encoding="ascii")
                            deadline = time.monotonic() + 90
                            while not Path(continue_file).exists():
                                if time.monotonic() >= deadline:
                                    raise TimeoutError("Timed out waiting for scoped memory pressure")
                                time.sleep(0.05)
                            page.evaluate('window.releasePressureGate(); window.pressureGateEnabled = false; window.releasePressureGate = null')
                        page.wait_for_function('window.outcome !== null', timeout=45000)
                        outcome = page.evaluate('window.outcome')
                        assert outcome == ({'error': 'AbortError'} if cancel else {'ok': True}), outcome
                    deadline = time.monotonic() + 10
                    while (worker_count() > baseline or not (created_workers - prior_workers)
                           or not (created_workers - prior_workers) <= destroyed_targets) and time.monotonic() < deadline:
                        page.wait_for_timeout(100)
                    assert worker_count() == baseline, 'Worker target remains after OCR'
                    new_workers = created_workers - prior_workers
                    assert new_workers, 'No real worker target creation observed'
                    assert new_workers <= destroyed_targets, 'Worker destruction event missing'
                if ready_file and index == 1:
                    print(json.dumps({'phase': 'pressure_cycle_complete',
                                      'browser_memory': memory_sample()}), flush=True)
                    done_file = Path(str(ready_file) + '.done')
                    done_file.write_text('pressure_cycle_done', encoding='ascii')
                    deadline = time.monotonic() + 90
                    while not Path(str(continue_file) + '.released').exists():
                        if time.monotonic() >= deadline:
                            raise TimeoutError('Timed out waiting for pressure release')
                        time.sleep(0.05)
                if cdp:
                    cdp.send('HeapProfiler.collectGarbage')
                    metrics = {m['name']: m['value'] for m in cdp.send('Performance.getMetrics')['metrics']}
                    samples.append(round(metrics['JSHeapUsedSize'] / 1048576, 2))
                else:
                    samples.append(None)
                memory_samples.append(memory_sample())
                if not summary_only or index == 0 or (index + 1) % 100 == 0 or index + 1 == cycles:
                    print(json.dumps({'cycle': index + 1, 'worker_targets': worker_count(),
                                  'page_js_heap_mib': samples[-1], 'browser_memory': memory_samples[-1]}), flush=True)
            assert not external, external[:5]
            metric = 'rss_mib' if darwin else 'private_mib'
            values = [sample[metric] for sample in memory_samples if sample is not None]
            window = min(50, len(values))
            memory_summary = ({f'min_{metric}': min(values), f'max_{metric}': max(values),
                               'first_window_mean_mib': round(sum(values[:window]) / window, 2),
                               'last_window_mean_mib': round(sum(values[-window:]) / window, 2),
                               'window_cycles': window, 'metric': metric} if values else None)
            print(json.dumps({'result': 'PASS', 'cycles': cycles, 'browser': browser.version, 'engine': engine,
                              'mode': 'preprocess-only' if preprocess_only else 'init-only' if init_only else 'full-ocr',
                              'elapsed_seconds': round(time.monotonic() - started, 2),
                              'page_js_heap_mib': [samples[0], samples[-1]] if summary_only else samples,
                              'memory_summary': memory_summary,
                              'memory_observation': ('cdp_and_sampled_descendants' if targets else 'sampled_descendants') if darwin else ('cdp' if targets else 'sampled_descendants'),
                              'created_workers': len(created_workers),
                              'destroyed_workers': len(created_workers & destroyed_targets),
                              'browser_memory': [memory_samples[0], memory_samples[-1]] if summary_only else memory_samples}), flush=True)
            context.close()
            print(json.dumps({"phase": "context_closed", "browser_memory": memory_sample()}), flush=True)
        finally:
            try:
                browser.close()
                if os.name == 'nt':
                    wait_for_process_exits(handles)
                elif darwin:
                    wait_for_darwin_exits(darwin_identities, darwin_baseline)
            finally:
                if os.name == 'nt':
                    close_process_handles(handles)
        print(json.dumps({'phase': 'browser_closed', 'sampled_exit_handles': len(handles),
                          'sampled_exit_identities': len(darwin_identities),
                          'exit_observation': 'sampled_pid_and_start_time' if darwin else ('retained_handles' if os.name == 'nt' else None)}), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cycles', type=int, default=20, choices=range(1, 1001), metavar='1-1000')
    parser.add_argument('--engine', choices=('chromium', 'firefox', 'webkit'), default='chromium')
    parser.add_argument('--summary-only', action='store_true', help='Print bounded progress and first/last samples')
    parser.add_argument('--ready-file', help='Signal when the first OCR worker is waiting at the pressure gate')
    parser.add_argument('--continue-file', help='Wait for this file before starting the first OCR recognition')
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--preprocess-only', action='store_true', help='Measure actual image preprocessing without starting OCR workers')
    modes.add_argument('--init-only', action='store_true', help='Measure preprocessing and real worker initialization/termination without recognition')
    args = parser.parse_args()
    run(args.cycles, args.engine, args.summary_only, args.preprocess_only, args.init_only,
        args.ready_file, args.continue_file)
