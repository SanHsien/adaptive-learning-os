"""Real local OCR success/cancellation cycles and browser worker observations.

Uses synthetic images only. Run with the same browser as browser_smoke.py.
"""
import argparse
import ctypes
import errno
from ctypes import wintypes
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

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
    """Snapshot process ancestry, identity, resident memory and command."""
    with subprocess.Popen(['/bin/ps', '-axo', 'pid=,ppid=,rss=,lstart=,command='],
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
        fields = line.split(maxsplit=8)
        if len(fields) < 8:
            raise RuntimeError("Unexpected macOS ps output")
        pid, parent, rss = fields[:3]
        started = " ".join(fields[3:8])
        command = fields[8] if len(fields) == 9 else ""
        if int(pid) != sampler_pid:
            rows[int(pid)] = (int(parent), int(rss), started, command)
    return rows


def darwin_descendants(rows, root):
    found = {root}
    while True:
        children = {pid for pid, row in rows.items() if row[0] in found} - found
        if not children:
            return found - {root}
        found.update(children)


def darwin_browser_root(executable):
    """Use the versioned Playwright installation, including sibling XPC bundles."""
    path = Path(executable).resolve()
    for parent in path.parents:
        if re.fullmatch(r'(?:webkit|firefox|chromium(?:_headless_shell)?)-[0-9]+', parent.name):
            return parent
    for parent in reversed(path.parents):
        if parent.suffix == '.app':
            return parent
    return path.parent


def darwin_browser_processes(rows, root, browser_root):
    """Include descendants and executables under the scoped browser installation."""
    prefix = str(browser_root).rstrip('/').casefold() + '/'
    descendants = darwin_descendants(rows, root)
    bundled = {pid for pid, row in rows.items()
               if row[3].casefold().startswith(prefix)}
    return descendants | bundled


class DarwinRusageInfoV0(ctypes.Structure):
    """Stable RUSAGE_INFO_V0 layout from macOS <sys/resource.h>."""

    _fields_ = [('ri_uuid', ctypes.c_uint8 * 16)] + [
        (name, ctypes.c_uint64) for name in (
            'ri_user_time', 'ri_system_time', 'ri_pkg_idle_wkups',
            'ri_interrupt_wkups', 'ri_pageins', 'ri_wired_size',
            'ri_resident_size', 'ri_phys_footprint', 'ri_proc_start_abstime',
            'ri_proc_exit_abstime')]


def darwin_rusage_reader():
    """Create a native process footprint reader once per smoke run."""
    libproc = ctypes.CDLL('/usr/lib/libproc.dylib', use_errno=True)
    read = libproc.proc_pid_rusage
    read.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_void_p]
    read.restype = ctypes.c_int

    expected_offsets = {
        'ri_user_time': 16,
        'ri_phys_footprint': 72,
        'ri_proc_start_abstime': 80,
        'ri_proc_exit_abstime': 88,
    }
    actual_offsets = {name: getattr(DarwinRusageInfoV0, name).offset
                      for name in expected_offsets}
    if ctypes.sizeof(DarwinRusageInfoV0) != 96 or actual_offsets != expected_offsets:
        raise RuntimeError(
            f'Unexpected macOS rusage_info_v0 layout: size={ctypes.sizeof(DarwinRusageInfoV0)}, '
            f'offsets={actual_offsets}')

    def sample(pid):
        info = DarwinRusageInfoV0()
        ctypes.set_errno(0)
        if read(pid, 0, ctypes.byref(info)) != 0:
            return None, ctypes.get_errno()
        return info, None

    info, error = sample(os.getpid())
    if info is None or not info.ri_phys_footprint or not info.ri_proc_start_abstime:
        raise RuntimeError(f'Native macOS rusage self-check failed: errno={error}')
    return sample


def darwin_browser_memory(rows, processes, identities, read_rusage):
    details = []
    missing = []
    footprint_bytes = 0
    for pid, kind in sorted(processes.items()):
        if pid not in rows:
            missing.append({'pid': pid, 'reason': 'absent_from_ps'})
            continue
        _, rss, started, _ = rows[pid]
        detail = {'pid': pid, 'type': kind, 'rss_mib': round(rss / 1024, 2)}
        info, error = read_rusage(pid)
        if info is None:
            missing.append({'pid': pid, 'reason': 'proc_pid_rusage', 'errno': error})
            identities.add((pid, started))
        else:
            footprint_bytes += info.ri_phys_footprint
            identities.add((pid, info.ri_proc_start_abstime))
            detail['physical_footprint_mib'] = round(info.ri_phys_footprint / 1048576, 2)
            detail['native_start_abstime'] = info.ri_proc_start_abstime
        details.append(detail)
    if not details:
        raise RuntimeError('No macOS browser process memory samples')
    return {'rss_mib': round(sum(rows[item['pid']][1] for item in details) / 1024, 2),
            'rss_includes_shared_pages': True,
            'physical_footprint_mib': round(footprint_bytes / 1048576, 2) if not missing else None,
            'sampled_physical_footprint_mib': round(footprint_bytes / 1048576, 2),
            'footprint_missing': missing,
            'processes': len(details), 'reported_processes': len(processes),
            'by_process': details}


def wait_for_darwin_exits(identities, baseline, browser_root, read_rusage):
    deadline = time.monotonic() + 10
    while True:
        rows = darwin_process_snapshot()
        remaining = set()
        for pid, native_start in identities:
            if pid not in rows:
                continue
            if isinstance(native_start, str):
                if rows[pid][2] == native_start:
                    remaining.add((pid, native_start))
                continue
            info, error = read_rusage(pid)
            if info is not None and info.ri_proc_start_abstime == native_start:
                remaining.add((pid, native_start))
            elif info is None and error != errno.ESRCH:
                raise RuntimeError(
                    f'Cannot verify macOS process exit for pid {pid}: errno={error}')
        new_processes = {
            (pid, rows[pid][2])
            for pid in darwin_browser_processes(rows, os.getpid(), browser_root)
        } - baseline
        if not remaining and not new_processes:
            return
        if time.monotonic() >= deadline:
            raise RuntimeError(
                f'macOS browser processes remain: identities={sorted(remaining, key=str)}, '
                f'new_processes={sorted(new_processes)}')
        time.sleep(0.1)


def darwin_recent_crash_reports(started_at, engine, observed_pids):
    """Return bounded crash metadata for browser PIDs sampled during this run."""
    report_dir = Path.home() / 'Library' / 'Logs' / 'DiagnosticReports'
    if not observed_pids or not report_dir.is_dir():
        return []
    patterns = {
        'chromium': re.compile(r'chrom|chrome|crashpad', re.IGNORECASE),
        'firefox': re.compile(r'firefox|plugin-container', re.IGNORECASE),
        'webkit': re.compile(r'webkit|playwright|minibrowser', re.IGNORECASE),
    }
    reports = []
    for path in report_dir.iterdir():
        if path.suffix not in ('.ips', '.crash') or not patterns[engine].search(path.name):
            continue
        try:
            stat = path.stat()
            if path.is_symlink() or stat.st_mtime < started_at or stat.st_size > 2 * 1024 * 1024:
                continue
            content = path.read_text(encoding='utf-8', errors='replace')
            if path.suffix == '.ips':
                decoder = json.JSONDecoder()
                content = content.lstrip()
                data, end = decoder.raw_decode(content)
                remainder = content[end:].strip()
                if remainder:
                    data = json.loads(remainder)
                if not isinstance(data, dict) or data.get('pid') not in observed_pids:
                    continue
                item = {'pid': data['pid']}
                for key, fields in (('exception', ('type', 'signal')), ('termination', ('namespace', 'code'))):
                    section = data.get(key)
                    if isinstance(section, dict):
                        item[key] = {field: section[field] for field in fields
                                     if isinstance(section.get(field), (str, int, float))}
            else:
                match = re.search(r'^Process:.*?\[(\d+)\]', content, re.MULTILINE)
                if not match or int(match.group(1)) not in observed_pids:
                    continue
                item = {'pid': int(match.group(1))}
                for line in content.splitlines()[:120]:
                    if line.startswith(('Exception Type:', 'Termination Reason:')):
                        key, value = line.split(':', 1)
                        item[key.lower().replace(' ', '_')] = value.strip()[:300]
        except (OSError, ValueError):
            continue
        item['modified_utc'] = datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat()
        reports.append(item)
    return sorted(reports, key=lambda item: item['modified_utc'], reverse=True)[:5]


def run(cycles, engine="chromium", summary_only=False, preprocess_only=False, init_only=False,
        ready_file=None, continue_file=None, branch="paired"):
    if branch not in ("paired", "success", "cancel"):
        raise ValueError("Invalid OCR branch")
    if branch != "paired" and (preprocess_only or init_only or ready_file):
        raise ValueError("Independent branch diagnostics require full OCR without pressure gate")
    branches = {"paired": (False, True), "success": (False,), "cancel": (True,)}[branch]
    if bool(ready_file) != bool(continue_file):
        raise ValueError("ready-file and continue-file must be provided together")
    if ready_file and (cycles != 3 or preprocess_only or init_only):
        raise ValueError("Pressure smoke requires three full OCR cycles")
    from playwright.sync_api import sync_playwright
    from browser_smoke import local_server

    with local_server() as origin, sync_playwright() as playwright:
        baseline_pids = set(descendant_pids(os.getpid())) if os.name == "nt" else set()
        handles = {}
        darwin = sys.platform == 'darwin'
        darwin_baseline = set()
        darwin_identities = set()
        started_at = time.time()
        browser_type = getattr(playwright, engine)
        browser_executable = browser_type.executable_path
        browser_root = darwin_browser_root(browser_executable) if darwin else None
        if darwin:
            read_rusage = darwin_rusage_reader()
            rows = darwin_process_snapshot()
            darwin_baseline = {
                (pid, rows[pid][2])
                for pid in darwin_browser_processes(rows, os.getpid(), browser_root)
            }
        executable = os.environ.get('PLAYWRIGHT_CHROMIUM_EXECUTABLE')
        options = {'executable_path': executable} if executable else ({'channel': 'chrome'} if os.name == 'nt' else {})
        if engine != 'chromium':
            options = {}
        browser = browser_type.launch(**options, headless=True, timeout=20000)
        context = None
        page = None
        current_operation = {'phase': 'context_setup', 'cycle': 0, 'branch': None}
        diagnostic_events = []

        def record_event(name):
            diagnostic_events.append({
                'event': name,
                'time_utc': datetime.now(timezone.utc).isoformat(),
                'operation': dict(current_operation),
            })
            del diagnostic_events[:-20]

        try:
            context = browser.new_context()
            page = context.new_page()
            page.on('crash', lambda *_: record_event('page_crash'))
            page.on('close', lambda *_: record_event('page_close'))
            context.on('close', lambda *_: record_event('context_close'))
            browser.on('disconnected', lambda *_: record_event('browser_disconnected'))
            external = []
            page.on('request', lambda request: external.append(request.url)
                    if not request.url.startswith((origin + '/', 'blob:', 'data:')) else None)
            current_operation['phase'] = 'navigate'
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
                    descendants = darwin_descendants(rows, os.getpid())
                    processes = {pid: ('descendant' if pid in descendants else 'installation_helper')
                                 for pid in darwin_browser_processes(rows, os.getpid(), browser_root)
                                 if (pid, rows[pid][2]) not in darwin_baseline}
                    if targets:
                        processes.update({item['id']: item['type'] for item in
                                          targets.send('SystemInfo.getProcessInfo')['processInfo']})
                    return darwin_browser_memory(rows, processes, darwin_identities, read_rusage)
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
            current_operation['phase'] = 'install_fixture_and_hooks'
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
                window.ocrPhase = null;
                window.pressureGateEnabled = false;
                window.releasePressureGate = null;
                Tesseract.createWorker = async (...args) => {
                    window.ocrPhase = "worker_initializing";
                    const worker = await original(...args);
                    window.ocrPhase = "worker_initialized";
                    const recognize = worker.recognize.bind(worker);
                    worker.recognize = (...params) => {
                        window.ocrPhase = "recognition_entered";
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
                    window.ocrPhase = "preprocessing";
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
            current_operation['phase'] = 'baseline_memory_sample'
            print(json.dumps({"phase": "baseline", "browser_memory": memory_sample()}), flush=True)
            samples = []
            memory_samples = []
            started = time.monotonic()
            for index in range(cycles):
                for cancel in branches:
                    current_operation.update({
                        'phase': 'start_ocr',
                        'cycle': index + 1,
                        'branch': 'cancel' if cancel else 'success',
                    })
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
                        current_operation['phase'] = 'wait_ocr_started'
                        page.wait_for_function(
                            'count => window.ocrStarted >= count || window.outcome !== null',
                            arg=expected, timeout=45000)
                        startup = page.evaluate('''() => ({started: window.ocrStarted,
                            phase: window.ocrPhase, outcome: window.outcome})''')
                        assert startup['started'] >= expected, f'OCR settled before recognition: {startup}'
                        if pressure_gate:
                            Path(ready_file).write_text("ocr_started", encoding="ascii")
                            deadline = time.monotonic() + 90
                            while not Path(continue_file).exists():
                                if time.monotonic() >= deadline:
                                    raise TimeoutError("Timed out waiting for scoped memory pressure")
                                time.sleep(0.05)
                            page.evaluate('window.releasePressureGate(); window.pressureGateEnabled = false; window.releasePressureGate = null')
                        current_operation['phase'] = 'wait_ocr_outcome'
                        page.wait_for_function('window.outcome !== null', timeout=45000)
                        outcome = page.evaluate('window.outcome')
                        assert outcome == ({'error': 'AbortError'} if cancel else {'ok': True}), outcome
                    deadline = time.monotonic() + 10
                    current_operation['phase'] = 'wait_worker_cleanup'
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
                    current_operation['phase'] = 'collect_js_heap'
                    cdp.send('HeapProfiler.collectGarbage')
                    metrics = {m['name']: m['value'] for m in cdp.send('Performance.getMetrics')['metrics']}
                    samples.append(round(metrics['JSHeapUsedSize'] / 1048576, 2))
                else:
                    samples.append(None)
                current_operation['phase'] = 'memory_sample'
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
            footprint_summary = None
            if darwin:
                footprints = [sample['physical_footprint_mib'] for sample in memory_samples]
                first = footprints[:window]
                last = footprints[-window:]
                footprint_summary = {
                    'complete_cycles': sum(value is not None for value in footprints),
                    'total_cycles': len(footprints),
                    'first_window_mean_mib': round(sum(first) / window, 2) if all(value is not None for value in first) else None,
                    'last_window_mean_mib': round(sum(last) / window, 2) if all(value is not None for value in last) else None,
                    'window_cycles': window,
                }
            print(json.dumps({'result': 'PASS', 'cycles': cycles, 'browser': browser.version, 'engine': engine,
                              'mode': 'preprocess-only' if preprocess_only else 'init-only' if init_only else 'full-ocr',
                              'branch_mode': branch,
                              'elapsed_seconds': round(time.monotonic() - started, 2),
                              'page_js_heap_mib': [samples[0], samples[-1]] if summary_only else samples,
                              'memory_summary': memory_summary,
                              'physical_footprint_summary': footprint_summary,
                              'memory_observation': ('cdp_and_sampled_descendants' if targets else 'sampled_descendants') if darwin else ('cdp' if targets else 'sampled_descendants'),
                              'created_workers': len(created_workers),
                              'destroyed_workers': len(created_workers & destroyed_targets),
                              'browser_memory': [memory_samples[0], memory_samples[-1]] if summary_only else memory_samples}), flush=True)
            current_operation['phase'] = 'context_close'
            context.close()
            print(json.dumps({"phase": "context_closed", "browser_memory": memory_sample()}), flush=True)
        except BaseException as error:
            failure = {
                'phase': 'failure_diagnostic',
                'error_type': type(error).__name__,
                'error': str(error)[:500],
                'operation': dict(current_operation),
                'branch_mode': branch,
                'page_closed': page.is_closed() if page is not None else None,
                'browser_connected': browser.is_connected(),
                'events': diagnostic_events[-20:],
            }
            if page is not None and not page.is_closed() and not any(
                    event['event'] == 'page_crash' for event in diagnostic_events):
                try:
                    failure['ocr_state'] = page.locator('html').evaluate(
                        '() => ({phase: window.ocrPhase, outcome: window.outcome})', timeout=1000)
                except Exception as diagnostic_error:
                    failure['ocr_state_error'] = type(diagnostic_error).__name__
            if darwin:
                try:
                    rows = darwin_process_snapshot()
                    process_ids = darwin_browser_processes(rows, os.getpid(), browser_root)
                    failure['processes'] = [
                        {
                            'pid': pid,
                            'parent_pid': rows[pid][0],
                            'rss_mib': round(rows[pid][1] / 1024, 2),
                            'command': Path(rows[pid][3].split(maxsplit=1)[0]).name,
                            'started': rows[pid][2],
                        }
                        for pid in sorted(process_ids) if pid in rows
                    ][:30]
                    observed_pids = {pid for pid, _ in darwin_identities}
                    failure['crash_reports'] = darwin_recent_crash_reports(started_at, engine, observed_pids)
                except Exception as diagnostic_error:
                    failure['diagnostic_error'] = type(diagnostic_error).__name__
            print(json.dumps(failure), flush=True)
            raise
        finally:
            cleanup = {'phase': 'browser_cleanup', 'browser_close': 'pending',
                       'process_exit': 'not_checked'}
            cleanup_error = None
            try:
                browser.close()
                cleanup['browser_close'] = 'completed'
            except Exception as error:
                cleanup['browser_close'] = {'error_type': type(error).__name__, 'error': str(error)[:300]}
                cleanup_error = error
            try:
                if os.name == 'nt':
                    wait_for_process_exits(handles)
                    cleanup['process_exit'] = 'confirmed_by_retained_handles'
                elif darwin:
                    wait_for_darwin_exits(darwin_identities, darwin_baseline,
                                          browser_root, read_rusage)
                    cleanup['process_exit'] = 'confirmed_by_native_start_time_and_process_scope'
            except Exception as error:
                cleanup['process_exit'] = {'error_type': type(error).__name__, 'error': str(error)[:500]}
                if cleanup_error is None:
                    cleanup_error = error
            finally:
                cleanup['retained_handle_count'] = len(handles)
                if os.name == 'nt':
                    close_process_handles(handles)
                cleanup['native_process_identities'] = len(darwin_identities)
                cleanup['events'] = diagnostic_events[-10:]
                if cleanup_error is None:
                    cleanup['result'] = 'PASS'
                else:
                    cleanup['result'] = 'INCOMPLETE'
                print(json.dumps(cleanup), flush=True)
            if cleanup_error is not None and sys.exc_info()[0] is None:
                raise cleanup_error
        print(json.dumps({'phase': 'browser_closed',
                          'sampled_exit_handles': cleanup['retained_handle_count'],
                          'sampled_exit_identities': len(darwin_identities),
                          'exit_observation': 'sampled_pid_and_start_time' if darwin else ('retained_handles' if os.name == 'nt' else None)}), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cycles', type=int, default=20, choices=range(1, 1001), metavar='1-1000')
    parser.add_argument('--engine', choices=('chromium', 'firefox', 'webkit'), default='chromium')
    parser.add_argument('--summary-only', action='store_true', help='Print bounded progress and first/last samples')
    parser.add_argument('--native-abi-only', action='store_true',
                        help='Verify the macOS rusage_info_v0 layout and proc_pid_rusage API')
    parser.add_argument('--ready-file', help='Signal when the first OCR worker is waiting at the pressure gate')
    parser.add_argument('--continue-file', help='Wait for this file before starting the first OCR recognition')
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--preprocess-only', action='store_true', help='Measure actual image preprocessing without starting OCR workers')
    modes.add_argument('--init-only', action='store_true', help='Measure preprocessing and real worker initialization/termination without recognition')
    parser.add_argument('--branch', choices=('paired', 'success', 'cancel'), default='paired',
                        help='Independent diagnostic branch; paired remains the formal acceptance mode')
    args = parser.parse_args()
    if args.native_abi_only:
        if sys.platform != 'darwin':
            parser.error('--native-abi-only requires macOS')
        read_rusage = darwin_rusage_reader()
        info, error = read_rusage(os.getpid())
        if info is None:
            raise RuntimeError(f'Native macOS rusage API self-check failed: errno={error}')
        print(json.dumps({
            'result': 'PASS',
            'api': 'proc_pid_rusage(RUSAGE_INFO_V0)',
            'structure_size': ctypes.sizeof(DarwinRusageInfoV0),
            'field_offsets': {
                name: getattr(DarwinRusageInfoV0, name).offset
                for name in ('ri_phys_footprint', 'ri_proc_start_abstime', 'ri_proc_exit_abstime')
            },
            'self_physical_footprint_mib': round(info.ri_phys_footprint / 1048576, 2),
            'self_native_start_abstime': info.ri_proc_start_abstime,
        }), flush=True)
        raise SystemExit(0)
    run(args.cycles, args.engine, args.summary_only, args.preprocess_only, args.init_only,
        args.ready_file, args.continue_file, args.branch)
