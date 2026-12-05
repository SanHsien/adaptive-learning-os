"""Keep a POSIX worker group anchored until its owner releases it."""

import os
import signal
import subprocess
import sys
import threading
import time


def retry_cleanup(operation):
    reported = False
    while True:
        try:
            operation()
            return
        except OSError as exc:
            if not reported:
                print(f'{type(exc).__name__}: {exc}', file=sys.stderr, flush=True)
                reported = True
            time.sleep(1)


def supervise(command):
    # This process is the session/group leader; the worker never owns the
    # control pipe. EOF therefore also covers abrupt server termination.
    try:
        worker = subprocess.Popen(command, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        worker = None

    def watch_owner():
        sys.stdin.buffer.read()
        if worker is not None:
            # A worker can create its own session. Reap it directly before
            # terminating the anchored group, including on owner death.
            retry_cleanup(worker.kill)
            worker.wait()
        retry_cleanup(lambda: os.killpg(os.getpgrp(), signal.SIGKILL))

    threading.Thread(target=watch_owner, daemon=True).start()
    print(worker.wait() if worker is not None else 1, flush=True)
    # Preserve group identity after the worker exits, until owner cleanup.
    threading.Event().wait()


class PosixWorker:
    def __init__(self, command, *, contained=False):
        env = os.environ.copy()
        if contained:
            env['ADAPTIVE_MACOS_CONTAINED'] = '1'
        self._supervisor = subprocess.Popen(
            [sys._base_executable, '-I', os.path.abspath(__file__), *command],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, start_new_session=True, close_fds=True, env=env,
        )
        self.pid = self._supervisor.pid
        self.returncode = None
        self._finished = threading.Event()
        self._reader = threading.Thread(target=self._read_status, daemon=True)
        self._reader.start()

    def _read_status(self):
        try:
            line = self._supervisor.stdout.readline()
            self.returncode = int(line) if line else -signal.SIGKILL
        except (OSError, ValueError):
            self.returncode = 1
        finally:
            self._finished.set()

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        if not self._finished.wait(timeout):
            raise subprocess.TimeoutExpired(self._supervisor.args, timeout)
        return self.returncode

    def communicate(self, timeout=None):
        self.wait(timeout)
        return None, None

    def close(self):
        self._supervisor.stdin.close()
        try:
            result = self._supervisor.wait(timeout=10)
        except subprocess.TimeoutExpired as exc:
            raise OSError('POSIX worker group cleanup not confirmed') from exc
        if result != -signal.SIGKILL:
            raise OSError('POSIX worker group cleanup not confirmed')
        self._reader.join(timeout=10)
        if self._reader.is_alive():
            raise OSError('POSIX worker status pipe did not close')
        self._supervisor.stdout.close()


if __name__ == '__main__':
    supervise(sys.argv[1:])
