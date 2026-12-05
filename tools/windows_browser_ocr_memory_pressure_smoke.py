"""Exercise OCR under measured Windows low-memory pressure on a disposable runner."""

import argparse
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from windows_browser_job_smoke import accounting
from windows_job import attach_job, close_job, resume_process


MIB = 1024**2
CHUNK = 64 * MIB
PHYSICAL_RESERVE = 512 * MIB
COMMIT_RESERVE = 1024 * MIB


class MemoryStatus(ctypes.Structure):
    _fields_ = [('length', wintypes.DWORD), ('load', wintypes.DWORD)] + [
        (name, ctypes.c_ulonglong) for name in (
            'total_phys', 'avail_phys', 'total_page', 'avail_page',
            'total_virtual', 'avail_virtual', 'avail_extended_virtual')]


kernel = ctypes.WinDLL('kernel32', use_last_error=True)
kernel.GlobalMemoryStatusEx.argtypes = (ctypes.POINTER(MemoryStatus),)
kernel.GlobalMemoryStatusEx.restype = wintypes.BOOL
kernel.CreateMemoryResourceNotification.argtypes = (ctypes.c_int,)
kernel.CreateMemoryResourceNotification.restype = wintypes.HANDLE
kernel.QueryMemoryResourceNotification.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL))
kernel.QueryMemoryResourceNotification.restype = wintypes.BOOL


def snapshot(notification):
    status = MemoryStatus()
    status.length = ctypes.sizeof(status)
    low = wintypes.BOOL()
    if not kernel.GlobalMemoryStatusEx(ctypes.byref(status)):
        raise ctypes.WinError(ctypes.get_last_error())
    if not kernel.QueryMemoryResourceNotification(notification, ctypes.byref(low)):
        raise ctypes.WinError(ctypes.get_last_error())
    return {'total_phys': status.total_phys, 'available_phys': status.avail_phys,
            'available_commit': status.avail_page, 'memory_load': status.load,
            'low_memory_notification': bool(low.value)}


def wait_file(path, child, timeout=75):
    deadline = time.monotonic() + timeout
    while not path.exists():
        if child.poll() is not None:
            raise RuntimeError(f'OCR exited before {path.name}: {child.returncode}')
        if time.monotonic() >= deadline:
            raise TimeoutError(f'OCR did not reach {path.name}')
        time.sleep(0.05)


def add_pressure(blocks, budget, current):
    if (len(blocks) * CHUNK + CHUNK > budget or
            current['available_phys'] < PHYSICAL_RESERVE + CHUNK or
            current['available_commit'] < COMMIT_RESERVE + CHUNK):
        return False
    block = bytearray(CHUNK)
    for offset in range(0, CHUNK, 4096):
        block[offset] = 1
    blocks.append(block)
    return True


def run(engine):
    # This deliberately creates machine-wide physical pressure. Never run on
    # a developer workstation; only the disposable GitHub-hosted Windows VM.
    if os.environ.get('GITHUB_ACTIONS') != 'true' or os.environ.get('RUNNER_ENVIRONMENT') != 'github-hosted':
        raise RuntimeError('Requires a disposable GitHub-hosted Windows runner')
    notification = kernel.CreateMemoryResourceNotification(0)  # LowMemoryResourceNotification
    if not notification:
        raise ctypes.WinError(ctypes.get_last_error())
    blocks = []
    child = job = None
    try:
        with tempfile.TemporaryDirectory(prefix='ocr-pressure-') as directory:
            ready = Path(directory) / 'ready'
            proceed = Path(directory) / 'continue'
            command = [sys.executable, '-u', str(Path(__file__).with_name('browser_ocr_resource_smoke.py')),
                       '--engine', engine, '--cycles', '3', '--ready-file', str(ready),
                       '--continue-file', str(proceed)]
            child = subprocess.Popen(command, creationflags=0x00000004)
            job = attach_job(child, memory_bytes=4 * 1024**3, active_processes=64)
            resume_process(child)
            wait_file(ready, child)
            before = snapshot(notification)
            if before['low_memory_notification']:
                raise RuntimeError('Runner already reports low memory before pressure')
            budget = min(before['total_phys'] * 85 // 100,
                         before['available_commit'] - COMMIT_RESERVE)
            deadline = time.monotonic() + 45
            while True:
                current = snapshot(notification)
                if current['low_memory_notification']:
                    break
                if time.monotonic() >= deadline or not add_pressure(blocks, budget, current):
                    raise RuntimeError(f'Low-memory notification not reached within bounds: {current}')
            print(json.dumps({'phase': 'pressure', 'before': before, 'during': current,
                              'allocated_bytes': len(blocks) * CHUNK}), flush=True)
            proceed.touch()
            done = Path(str(ready) + '.done')
            deadline = time.monotonic() + 75
            samples = low_samples = replenishments = 0
            while not done.exists():
                if child.poll() is not None:
                    raise RuntimeError(f'OCR exited during pressure: {child.returncode}')
                if time.monotonic() >= deadline:
                    raise TimeoutError('OCR did not complete the pressure cycle')
                current = snapshot(notification)
                samples += 1
                if current['low_memory_notification']:
                    low_samples += 1
                elif add_pressure(blocks, budget, current):
                    replenishments += 1
                time.sleep(0.05)
            during_end = snapshot(notification)
            print(json.dumps({'phase': 'pressure_samples', 'samples': samples,
                              'low_samples': low_samples, 'replenishments': replenishments,
                              'allocated_bytes': len(blocks) * CHUNK}), flush=True)
            blocks.clear()
            deadline = time.monotonic() + 15
            after = snapshot(notification)
            while after['low_memory_notification'] and time.monotonic() < deadline:
                time.sleep(0.2)
                after = snapshot(notification)
            print(json.dumps({'phase': 'release', 'during_end': during_end, 'after': after}), flush=True)
            if after['low_memory_notification']:
                raise RuntimeError('Low-memory notification persisted after releasing allocation')
            if not low_samples or not during_end['low_memory_notification']:
                raise RuntimeError('Low-memory notification not observed during and at end of OCR cycle')
            Path(str(proceed) + '.released').touch()
            if child.wait(timeout=90) != 0:
                raise RuntimeError(f'OCR smoke exit {child.returncode}')
            total, active = accounting(job)
            deadline = time.monotonic() + 5
            while active and time.monotonic() < deadline:
                time.sleep(0.05)
                total, active = accounting(job)
            if active or total <= 2:
                raise RuntimeError(f'Unexpected Job accounting: total={total}, active={active}')
            print(json.dumps({'result': 'PASS', 'engine': engine,
                              'job_total_processes': total, 'job_active_before_cleanup': active}), flush=True)
    finally:
        blocks.clear()
        try:
            if job:
                close_job(job)
            elif child is not None and child.poll() is None:
                child.kill()
            if child is not None:
                child.wait(timeout=10)
        finally:
            close_job(notification)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--engine', choices=('chromium', 'firefox', 'webkit'), required=True)
    run(parser.parse_args().engine)
