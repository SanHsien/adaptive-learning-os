"""Observe all members of a private Windows Job during an OCR exit smoke."""
import argparse
import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import subprocess
import sys
import time

from windows_job import (
    EXTENDED_LIMIT_INFORMATION, JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS,
    JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE, close_job, kernel32, resume_process,
)


class Accounting(ctypes.Structure):
    _fields_ = [(name, ctypes.c_longlong) for name in (
        'TotalUserTime', 'TotalKernelTime', 'ThisPeriodTotalUserTime',
        'ThisPeriodTotalKernelTime')] + [(name, wintypes.DWORD) for name in (
        'TotalPageFaultCount', 'TotalProcesses', 'ActiveProcesses',
        'TotalTerminatedProcesses')]


kernel32.QueryInformationJobObject.argtypes = (
    wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD, wintypes.LPVOID)
kernel32.QueryInformationJobObject.restype = wintypes.BOOL
kernel32.TerminateJobObject.argtypes = (wintypes.HANDLE, wintypes.UINT)
kernel32.TerminateJobObject.restype = wintypes.BOOL


def accounting(job):
    result = Accounting()
    if not kernel32.QueryInformationJobObject(job, 1, ctypes.byref(result),
                                               ctypes.sizeof(result), None):
        raise ctypes.WinError(ctypes.get_last_error())
    return result.TotalProcesses, result.ActiveProcesses


def run(engine, terminate):
    job = kernel32.CreateJobObjectW(None, None)
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    child = None
    assigned = False
    try:
        # Keep breakaway disabled and guarantee cleanup even if accounting fails.
        # The successful exit assertion below is evaluated before closing this job.
        limits = EXTENDED_LIMIT_INFORMATION()
        limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not kernel32.SetInformationJobObject(
                job, JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS,
                ctypes.byref(limits), ctypes.sizeof(limits)):
            raise ctypes.WinError(ctypes.get_last_error())
        command = [sys.executable, '-u', str(Path(__file__).with_name('browser_ocr_close_smoke.py')),
                   '--engine', engine]
        if terminate:
            command.append('--os-terminate')
        child = subprocess.Popen(command, creationflags=0x00000004)
        if not kernel32.AssignProcessToJobObject(job, int(child._handle)):
            raise ctypes.WinError(ctypes.get_last_error())
        assigned = True
        resume_process(child)
        peak_active = 0
        deadline = time.monotonic() + 120
        while child.poll() is None:
            _, active = accounting(job)
            peak_active = max(peak_active, active)
            if time.monotonic() >= deadline:
                raise TimeoutError('OCR smoke did not finish within 120 seconds')
            time.sleep(0.05)
        # No job termination or close has occurred yet. Count every member,
        # including the smoke harness, Playwright driver and transient children.
        deadline = time.monotonic() + 5
        total, active = accounting(job)
        while active and time.monotonic() < deadline:
            time.sleep(0.05)
            total, active = accounting(job)
        print(json.dumps({'engine': engine, 'os_termination': terminate,
                          'child_exit': child.returncode, 'job_total_processes': total,
                          'job_peak_sampled_active': peak_active,
                          'job_active_before_cleanup': active}), flush=True)
        assert child.returncode == 0 and total > 2 and peak_active > 2 and active == 0
    finally:
        try:
            if assigned and accounting(job)[1]:
                if not kernel32.TerminateJobObject(job, 1):
                    raise ctypes.WinError(ctypes.get_last_error())
            elif child is not None and not assigned and child.poll() is None:
                child.kill()
            if child is not None:
                child.wait(timeout=10)
        finally:
            close_job(job)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--engine', choices=('chromium', 'firefox', 'webkit'), required=True)
    parser.add_argument('--os-terminate', action='store_true')
    args = parser.parse_args()
    run(args.engine, args.os_terminate)
