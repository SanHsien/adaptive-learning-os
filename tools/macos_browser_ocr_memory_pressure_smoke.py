"""Observe genuine macOS memory pressure during three browser OCR cycles.

Run only on a disposable GitHub-hosted macOS runner. Bounded allocation is
released before the third cycle; no simulated pressure notification is used.
"""
import argparse
import json
import mmap
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time

MIB = 1024**2
CHUNK = 64 * MIB
RESERVE = 512 * MIB


def sysctl(name):
    return int(subprocess.check_output(['/usr/sbin/sysctl', '-n', name], text=True).strip())


def snapshot():
    # The kernel pressure level bitmask: normal=1, warning=2, critical=4.
    level = sysctl('kern.memorystatus_vm_pressure_level')
    free = subprocess.check_output(['/usr/bin/memory_pressure', '-Q'], text=True)
    import re
    match = re.search(r'System-wide memory free percentage:\s*(\d+)%', free)
    if not match:
        raise RuntimeError(f'Cannot parse memory_pressure -Q: {free}')
    return {'level': level, 'free_percent': int(match.group(1))}


def wait_file(path, child, timeout=75):
    deadline = time.monotonic() + timeout
    while not path.exists():
        if child.poll() is not None:
            raise RuntimeError(f'OCR exited before {path.name}: {child.returncode}')
        if time.monotonic() >= deadline:
            raise TimeoutError(f'OCR did not reach {path.name}')
        time.sleep(0.1)


def add_block(blocks, total, budget, state):
    # The percentage includes reclaimable memory; retain an explicit reserve
    # and never allocate more than 75% of the runner's physical capacity.
    if len(blocks) * CHUNK + CHUNK > budget or total * state['free_percent'] // 100 < RESERVE + CHUNK:
        return False
    block = mmap.mmap(-1, CHUNK)
    try:
        # Sparse page markers compress readily under Darwin's memory compressor.
        # Fill each block with independent random bytes to exercise real pressure.
        for offset in range(0, CHUNK, MIB):
            block[offset:offset + MIB] = os.urandom(MIB)
        blocks.append(block)
    except BaseException:
        block.close()
        raise
    return True


def release(blocks):
    while blocks:
        blocks.pop().close()


def run(engine):
    if sys.platform != 'darwin' or os.environ.get('GITHUB_ACTIONS') != 'true' or os.environ.get('RUNNER_ENVIRONMENT') != 'github-hosted':
        raise RuntimeError('Requires a disposable GitHub-hosted macOS runner')
    blocks = []
    child = None
    try:
        with tempfile.TemporaryDirectory(prefix='macos-ocr-pressure-') as directory:
            ready = Path(directory) / 'ready'
            proceed = Path(directory) / 'continue'
            child = subprocess.Popen([sys.executable, '-u', str(Path(__file__).with_name('browser_ocr_resource_smoke.py')),
                                      '--engine', engine, '--cycles', '3', '--ready-file', str(ready),
                                      '--continue-file', str(proceed)], start_new_session=True)
            wait_file(ready, child)
            total = sysctl('hw.memsize')
            before = snapshot()
            if before['level'] != 1:
                raise RuntimeError(f'Runner already under pressure: {before}')
            budget = total * 75 // 100
            deadline = time.monotonic() + 90
            current = before
            while current['level'] == 1:
                if time.monotonic() >= deadline or not add_block(blocks, total, budget, current):
                    raise RuntimeError(f'Native pressure not reached within bounds: {current}, allocated={len(blocks) * CHUNK}')
                current = snapshot()
            print(json.dumps({'phase': 'pressure', 'before': before, 'during': current, 'physical_bytes': total,
                              'allocated_bytes': len(blocks) * CHUNK}), flush=True)
            proceed.touch()
            done = Path(str(ready) + '.done')
            deadline = time.monotonic() + 75
            samples = pressured = 0
            while not done.exists():
                if child.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError('OCR pressure cycle exited or timed out')
                current = snapshot()
                samples += 1
                if current['level'] in (2, 4):
                    pressured += 1
                else:
                    add_block(blocks, total, budget, current)
                time.sleep(0.1)
            end = snapshot()
            print(json.dumps({'phase': 'pressure_samples', 'samples': samples, 'pressured_samples': pressured,
                              'allocated_bytes': len(blocks) * CHUNK, 'end': end}), flush=True)
            release(blocks)
            deadline = time.monotonic() + 30
            after = snapshot()
            while after['level'] != 1 and time.monotonic() < deadline:
                time.sleep(0.5)
                after = snapshot()
            print(json.dumps({'phase': 'release', 'after': after}), flush=True)
            if not pressured or end['level'] not in (2, 4) or after['level'] != 1:
                raise RuntimeError('Native pressure during OCR or recovery was not established')
            Path(str(proceed) + '.released').touch()
            if child.wait(timeout=90) != 0:
                raise RuntimeError(f'OCR smoke exit {child.returncode}')
            print(json.dumps({'result': 'PASS', 'engine': engine, 'ocr_exit': child.returncode}), flush=True)
    finally:
        release(blocks)
        if child is not None and child.poll() is None:
            os.killpg(child.pid, signal.SIGKILL)
            child.wait(timeout=10)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--engine', choices=('chromium', 'firefox', 'webkit'), required=True)
    run(parser.parse_args().engine)
