"""Opt-in Windows resource smoke for a real, locally synthesized Whisper workload.

Outputs only process measurements. The synthetic media and transcript are temporary.
"""

import argparse
import ctypes
import json
import math
import os
import re
import subprocess
import tempfile
import time
from ctypes import wintypes
from pathlib import Path

from local_server import ROOT, launch_worker, stop_process_tree
from real_whisper_inference_cancel_smoke import synthetic_audio
from transcribe_local import MAX_AUDIO_SECONDS, MAX_BYTES, SAMPLE_RATE, decode_bounded


class ProcessMemoryCounters(ctypes.Structure):
    _fields_ = [('cb', wintypes.DWORD), ('PageFaultCount', wintypes.DWORD),
                ('PeakWorkingSetSize', ctypes.c_size_t), ('WorkingSetSize', ctypes.c_size_t),
                ('QuotaPeakPagedPoolUsage', ctypes.c_size_t),
                ('QuotaPagedPoolUsage', ctypes.c_size_t),
                ('QuotaPeakNonPagedPoolUsage', ctypes.c_size_t),
                ('QuotaNonPagedPoolUsage', ctypes.c_size_t),
                ('PagefileUsage', ctypes.c_size_t), ('PeakPagefileUsage', ctypes.c_size_t)]


class ProcessEntry(ctypes.Structure):
    _fields_ = [('dwSize', wintypes.DWORD), ('cntUsage', wintypes.DWORD),
                ('th32ProcessID', wintypes.DWORD), ('th32DefaultHeapID', ctypes.c_size_t),
                ('th32ModuleID', wintypes.DWORD), ('cntThreads', wintypes.DWORD),
                ('th32ParentProcessID', wintypes.DWORD), ('pcPriClassBase', wintypes.LONG),
                ('dwFlags', wintypes.DWORD), ('szExeFile', wintypes.WCHAR * 260)]


def descendant_pids(root_pid):
    kernel = ctypes.windll.kernel32
    kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    snapshot = kernel.CreateToolhelp32Snapshot(0x2, 0)
    if snapshot == ctypes.c_void_p(-1).value:
        raise ctypes.WinError()
    try:
        entry = ProcessEntry()
        entry.dwSize = ctypes.sizeof(entry)
        children = {}
        if kernel.Process32FirstW(snapshot, ctypes.byref(entry)):
            while True:
                children.setdefault(entry.th32ParentProcessID, []).append(entry.th32ProcessID)
                if not kernel.Process32NextW(snapshot, ctypes.byref(entry)):
                    break
        found = [root_pid]
        for pid in found:
            found.extend(child for child in children.get(pid, ()) if child not in found)
        return found
    finally:
        kernel.CloseHandle(snapshot)


def process_memory_bytes(handle):
    counters = ProcessMemoryCounters()
    counters.cb = ctypes.sizeof(counters)
    success = ctypes.windll.psapi.GetProcessMemoryInfo(
        handle, ctypes.byref(counters), counters.cb)
    if not success:
        raise ctypes.WinError()
    return counters.WorkingSetSize


def process_cpu_seconds(handle):
    created, exited, kernel, user = (wintypes.FILETIME() for _ in range(4))
    success = ctypes.windll.kernel32.GetProcessTimes(
        handle, ctypes.byref(created), ctypes.byref(exited),
        ctypes.byref(kernel), ctypes.byref(user))
    if not success:
        raise ctypes.WinError()

    def seconds(value):
        return ((value.dwHighDateTime << 32) | value.dwLowDateTime) / 10_000_000

    return seconds(kernel) + seconds(user)


def retain_process_handles(pids, handles):
    import _winapi

    for pid in pids:
        if pid in handles:
            continue
        try:
            handles[pid] = _winapi.OpenProcess(0x00100000, False, pid)
        except OSError as error:
            if error.winerror != 87:  # Process already exited before OpenProcess.
                raise


def wait_for_process_exits(handles):
    import _winapi

    for pid, handle in handles.items():
        if _winapi.WaitForSingleObject(handle, 5000) != _winapi.WAIT_OBJECT_0:
            raise RuntimeError(f"Sampled process {pid} did not exit")


def close_process_handles(handles):
    import _winapi

    for handle in handles.values():
        _winapi.CloseHandle(handle)


def sample_process_tree(root_pid, cpu_by_pid, exit_handles=None):
    kernel = ctypes.windll.kernel32
    kernel.OpenProcess.restype = wintypes.HANDLE
    memory = 0
    count = 0
    pids = descendant_pids(root_pid)
    if exit_handles is not None:
        retain_process_handles(pids, exit_handles)
    for pid in pids:
        handle = kernel.OpenProcess(0x1000 | 0x10, False, pid)
        if not handle:
            continue  # The process may exit between snapshot and opening.
        try:
            try:
                memory += process_memory_bytes(handle)
                cpu_by_pid[pid] = max(cpu_by_pid.get(pid, 0), process_cpu_seconds(handle))
                count += 1
            except OSError:
                pass  # Process raced with sampler.
        finally:
            kernel.CloseHandle(handle)
    return memory, count


def gpu_memory_sample(pids):
    pattern = '^pid_(' + '|'.join(str(int(pid)) for pid in pids) + ')_'
    command = (
        "Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUProcessMemory "
        "-ErrorAction Stop | Where-Object {$_.Name -match '" + pattern + "'} | "
        "Select-Object DedicatedUsage,SharedUsage,TotalCommitted | ConvertTo-Json -Compress"
    )
    result = subprocess.run(
        ['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', command],
        capture_output=True, text=True, timeout=15, check=True)
    rows = json.loads(result.stdout) if result.stdout.strip() else []
    if isinstance(rows, dict):
        rows = [rows]
    if not rows:
        return None
    return {key: sum(int(row[key]) for row in rows)
            for key in ('DedicatedUsage', 'SharedUsage', 'TotalCommitted')}


def try_gpu_memory_sample(pids):
    try:
        return gpu_memory_sample(pids), False
    except (subprocess.TimeoutExpired, subprocess.CalledProcessError):
        return None, True


def long_audio(target, duration_seconds, *, encoding_rate=None):
    """Encode exact-duration repeated synthetic speech as lossless M4A."""
    import av
    import numpy as np

    short = target.with_suffix('.wav')
    synthetic_audio(short, 30)
    speech = decode_bounded(short)
    pcm = (speech * 32768).astype(np.int16)
    # A 12 kHz mono 16-bit hour fits the upload limit even without compression.
    rate = encoding_rate or (SAMPLE_RATE if os.name == 'nt' else 12000)
    if rate != SAMPLE_RATE:
        resampler = av.AudioResampler(format='s16', layout='mono', rate=rate)
        frame = av.AudioFrame.from_ndarray(pcm.reshape(1, -1), format='s16', layout='mono')
        frame.sample_rate = SAMPLE_RATE
        frames = resampler.resample(frame) + resampler.resample(None)
        pcm = np.concatenate([item.to_ndarray().reshape(-1) for item in frames])
    total = duration_seconds * rate
    with av.open(str(target), 'w') as container:
        stream = container.add_stream('alac', rate=rate)
        stream.layout = 'mono'
        for offset in range(0, total, rate):
            indices = np.arange(offset, min(total, offset + rate)) % len(pcm)
            frame = av.AudioFrame.from_ndarray(
                pcm[indices].reshape(1, -1), format='s16', layout='mono')
            frame.sample_rate = rate
            for packet in stream.encode(frame):
                container.mux(packet)
        for packet in stream.encode(None):
            container.mux(packet)
    short.unlink()
    if not 0 < target.stat().st_size <= MAX_BYTES:
        raise ValueError('Synthetic audio exceeds the production file limit')


def validate_timeline(target, duration):
    def seconds(value):
        h, m, rest = value.split(':')
        return int(h) * 3600 + int(m) * 60 + float(rest.replace(',', '.'))

    timestamps = re.findall(r'^(\d{2}:\d{2}:\d{2},\d{3}) --> (\d{2}:\d{2}:\d{2},\d{3})$',
                            target.read_text(encoding='utf-8'), re.MULTILINE)
    previous = 0
    windows = set()
    for index, (start_text, end_text) in enumerate(timestamps, 1):
        start, end = seconds(start_text), seconds(end_text)
        assert previous <= start < end <= duration + 0.1, (
            f'Invalid or overlapping cue {index}: previous={previous:.3f}, '
            f'start={start:.3f}, end={end:.3f}, duration={duration}'
        )
        previous = end
        # A cue may legitimately straddle an inference-window boundary.
        # Count every 120-second window it overlaps, not only the window in
        # which its start timestamp falls.
        first_window = int(start // 120)
        last_window = int(math.nextafter(end, -math.inf) // 120)
        windows.update(range(first_window, last_window + 1))
    missing = sorted(set(range(math.ceil(duration / 120))) - windows)
    assert not missing, f'Missing speech in 120-second windows: {missing}'
    assert previous >= duration - 15, 'Transcript ends too early'
    return len(timestamps), previous


def main():
    parser = argparse.ArgumentParser(description='Sample real Whisper process-tree resources')
    parser.add_argument('--duration-seconds', type=int, default=45, choices=range(30, MAX_AUDIO_SECONDS + 1), metavar='30..3600')
    parser.add_argument('--device', choices=('cpu', 'cuda'), default='cpu')
    parser.add_argument('--model', choices=('small', 'medium', 'large-v2', 'large-v3-turbo'), default='small')
    parser.add_argument('--gpu-memory', action='store_true', help='Sample Windows GPU process memory')
    parser.add_argument('--batched', action='store_true')
    options = parser.parse_args()
    if options.gpu_memory and options.device != 'cuda':
        parser.error('--gpu-memory requires --device cuda')
    if os.name != 'nt':
        raise RuntimeError('Windows process counters required')
    interpreter = ROOT / '.venv' / 'Scripts' / 'python.exe'
    if not interpreter.is_file():
        raise RuntimeError('Project .venv with faster-whisper is required')
    with tempfile.TemporaryDirectory(prefix='adaptive-whisper-resource-') as directory:
        source = Path(directory) / 'synthetic.m4a'
        target = Path(directory) / 'output.srt'
        long_audio(source, options.duration_seconds)
        assert len(decode_bounded(source)) == options.duration_seconds * SAMPLE_RATE
        if options.device == 'cuda':
            dll_dirs = list((ROOT / '.venv' / 'Lib' / 'site-packages' / 'nvidia').glob('*/bin'))
            os.environ['PATH'] = os.pathsep.join([*(str(p) for p in dll_dirs), os.environ['PATH']])
        command = [str(interpreter), str(ROOT / 'tools' / 'transcribe_local.py'),
                   str(source), '--output', str(target), '--model', options.model, '--device', options.device]
        if options.batched:
            command.append('--batched')
        process = launch_worker(command)
        start = time.monotonic()
        peak_bytes = 0
        peak_processes = 0
        cpu_by_pid = {}
        samples = 0
        gpu_samples = 0
        gpu_present = 0
        gpu_errors = 0
        gpu_peaks = {}
        next_gpu_sample = start
        exit_handles = {}
        try:
            retain_process_handles([process.pid], exit_handles)
            if process.pid not in exit_handles:
                raise RuntimeError('Worker exited before its handle could be retained')
            while process.poll() is None:
                if time.monotonic() - start > 1800:
                    raise TimeoutError('Whisper transcription exceeded the bounded runtime')
                memory_bytes, count = sample_process_tree(process.pid, cpu_by_pid, exit_handles)
                peak_bytes = max(peak_bytes, memory_bytes)
                peak_processes = max(peak_processes, count)
                samples += 1
                if options.gpu_memory and time.monotonic() >= next_gpu_sample:
                    gpu_samples += 1
                    values, failed = try_gpu_memory_sample(descendant_pids(process.pid))
                    gpu_errors += int(failed)
                    if values is not None:
                        gpu_present += 1
                        for key, value in values.items():
                            gpu_peaks[key] = max(gpu_peaks.get(key, 0), value)
                    next_gpu_sample = time.monotonic() + 1
                time.sleep(.25)
            _, error = process.communicate(timeout=15)
            sample_process_tree(process.pid, cpu_by_pid, exit_handles)
            assert process.returncode == 0, f'Whisper exited with {process.returncode}: {error[-400:]!r}'
            assert target.is_file() and target.stat().st_size > 0, 'No SRT produced'
            cues, last_cue = validate_timeline(target, options.duration_seconds)
            if options.gpu_memory and not gpu_present:
                raise RuntimeError('No GPU process memory counter rows observed')
            report = {
                'result': 'PASS', 'workload': 'synthetic repeated Chinese speech',
                'requested_audio_seconds': options.duration_seconds,
                'device': options.device, 'batched': options.batched, 'cue_count': cues, 'last_cue_seconds': last_cue,
                'source_bytes': source.stat().st_size,
                'wall_seconds': round(time.monotonic() - start, 2),
                'sampled_process_tree_cpu_seconds': round(sum(cpu_by_pid.values()), 2),
                'sampled_peak_tree_working_set_mib': round(peak_bytes / 1048576, 1),
                'max_sampled_processes': peak_processes,
                'samples': samples,
                'model': options.model,
                'compute_type': 'int8',
                'gpu_memory_samples': gpu_samples,
                'gpu_memory_samples_with_rows': gpu_present,
                'gpu_memory_sample_errors': gpu_errors,
                'sampled_peak_gpu_memory_mib': {
                    key: round(value / 1048576, 2) for key, value in gpu_peaks.items()
                },
            }
        finally:
            try:
                stop_process_tree(process)
                process.communicate(timeout=15)
                wait_for_process_exits(exit_handles)
            finally:
                close_process_handles(exit_handles)
        report['sampled_processes_exited'] = len(exit_handles)
    if Path(directory).exists():
        raise RuntimeError('Smoke temporary directory still exists')
    report['temporary_directory_removed'] = True
    print(json.dumps(report, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
