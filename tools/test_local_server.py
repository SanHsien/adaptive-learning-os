"""Synthetic HTTP integration checks; no Whisper model or personal files."""

import http.client
import json
import os
import socket
import subprocess
import sys
import threading
import time
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from local_server import Handler, LocalServer, launch_worker, stop_process_tree


WAV = b'RIFF\x24\x00\x00\x00WAVEfmt '


class ServerTests(unittest.TestCase):
    def test_loopback_server_binds_without_hostname_resolution(self):
        with patch('socket.getfqdn', side_effect=AssertionError('unexpected hostname lookup')):
            with LocalServer(('127.0.0.1', 0), Handler) as server:
                self.assertEqual(server.server_name, '127.0.0.1')
                self.assertEqual(server.server_port, server.socket.getsockname()[1])
                self.assertGreater(server.server_port, 0)

    @unittest.skipUnless(os.name == 'nt', 'Windows file-sharing semantics')
    def test_temp_cleanup_retries_locked_file(self):
        import tempfile
        watchdog = Path(__file__).resolve().with_name('temp_cleanup.py')
        with tempfile.TemporaryDirectory(prefix='adaptive-test-') as scratch:
            target = Path(scratch) / 'owned'
            target.mkdir()
            material = target / 'input.wav'
            with material.open('wb') as locked:
                locked.write(WAV)
                locked.flush()
                worker = subprocess.Popen([sys._base_executable, '-I', str(watchdog), str(target)],
                                          stdin=subprocess.PIPE, stdout=subprocess.PIPE)
                try:
                    self.assertEqual(worker.stdout.read(1), b'1')
                    worker.stdin.close()
                    with self.assertRaises(subprocess.TimeoutExpired):
                        worker.wait(timeout=.5)
                    self.assertTrue(material.exists())
                finally:
                    locked.close()
                    if not worker.stdin.closed:
                        worker.stdin.close()
                    try:
                        worker.wait(timeout=10)
                    finally:
                        worker.stdout.close()
                self.assertEqual(worker.returncode, 0)
                self.assertFalse(target.exists())

    def test_temp_cleanup_rejects_replacement_directory(self):
        import tempfile
        watchdog = Path(__file__).resolve().with_name('temp_cleanup.py')
        with tempfile.TemporaryDirectory(prefix='adaptive-test-') as scratch:
            root = Path(scratch)
            target = root / 'owned'
            target.mkdir()
            (target / 'original.txt').write_text('synthetic', encoding='utf-8')
            with subprocess.Popen([sys._base_executable, '-I', str(watchdog), str(target)],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE) as worker:
                try:
                    self.assertEqual(worker.stdout.read(1), b'1')
                    target.rename(root / 'original')
                    target.mkdir()
                    (target / 'sentinel.txt').write_text('preserve', encoding='utf-8')
                finally:
                    worker.stdin.close()
                self.assertEqual(worker.wait(timeout=10), 1)
                self.assertEqual((target / 'sentinel.txt').read_text(encoding='utf-8'), 'preserve')
                self.assertEqual((root / 'original' / 'original.txt').read_text(encoding='utf-8'), 'synthetic')

    @unittest.skipUnless(os.name in ('nt', 'posix'),
                         'independent temporary directory cleanup watchdog')
    def test_http_abrupt_host_exit_cleans_partial_upload(self):
        import tempfile
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            unrelated = root / 'adaptive-transcribe-unrelated'
            unrelated.mkdir()
            (unrelated / 'keep.txt').write_text('synthetic sentinel')
            host_code = (
                'import os,sys,tempfile,json; from local_server import LocalServer,Handler; '
                'tempfile.tempdir=sys.argv[1]; server=LocalServer(("127.0.0.1",0),Handler); '
                'print(json.dumps([os.getpid(),server.server_port,server.token]),flush=True); '
                'server.serve_forever()'
            )
            host = subprocess.Popen([sys._base_executable, '-c', host_code, scratch],
                                    cwd=Path(__file__).resolve().parent,
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            conn = None
            try:
                pid, port, token = json.loads(host.stdout.readline())
                self.assertEqual(pid, host.pid)
                conn = http.client.HTTPConnection('127.0.0.1', port, timeout=5)
                conn.request('POST', '/api/transcribe', body=WAV + bytes(512 * 1024), headers={
                    'Origin': f'http://127.0.0.1:{port}', 'X-Local-Token': token,
                    'X-Job-ID': str(uuid.uuid4()), 'X-Media-Extension': '.wav',
                    'Content-Length': '1048576',
                })
                deadline = time.monotonic() + 10
                files = []
                observed = b''
                while time.monotonic() < deadline:
                    files = list(root.glob('adaptive-transcribe-*/input.wav'))
                    if files:
                        with files[0].open('rb') as stream:
                            observed = stream.read(len(WAV))
                        if observed == WAV:
                            break
                    time.sleep(.05)
                self.assertEqual(len(files), 1)
                self.assertEqual(observed, WAV, 'partial material was not written to disk')
                folder = files[0].parent
                host.kill()
                self.assertNotEqual(host.wait(timeout=10), 0)
                deadline = time.monotonic() + 10
                while folder.exists() and time.monotonic() < deadline:
                    time.sleep(.05)
                self.assertFalse(folder.exists(), 'partial material survived host exit')
                self.assertEqual((unrelated / 'keep.txt').read_text(), 'synthetic sentinel')
            finally:
                if conn is not None:
                    conn.close()
                if host.poll() is None:
                    host.kill()
                host.wait(timeout=10)
                host.stdout.close()

    @unittest.skipUnless(os.name == 'nt', 'Windows Job Objects and cleanup watchdog')
    def test_http_abrupt_host_exit_cleans_active_worker(self):
        import tempfile
        import _winapi
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            marker = root / 'ready.json'
            sentinel = root / 'unrelated.txt'
            sentinel.write_text('keep')
            worker_code = (
                'import json,os,pathlib,subprocess,sys,time; '
                'source=open(sys.argv[1],"rb"); assert source.read(4)==b"RIFF"; '
                'child=subprocess.Popen([sys.executable,"-c","import time;time.sleep(45)"]); '
                'marker=pathlib.Path(sys.argv[2]); temporary=marker.with_suffix(".tmp"); '
                'temporary.write_text(json.dumps([os.getpid(),child.pid])); temporary.replace(marker); '
                'time.sleep(45)'
            )
            host_code = (
                'import os,sys,tempfile,json,local_server as module; '
                'tempfile.tempdir=sys.argv[1]; original=module.launch_worker; '
                'module.launch_worker=lambda command: original([sys.executable,"-c",sys.argv[2],command[2],sys.argv[3]]); '
                'server=module.LocalServer(("127.0.0.1",0),module.Handler); '
                'print(json.dumps([os.getpid(),server.server_port,server.token]),flush=True); '
                'server.serve_forever()'
            )
            host = subprocess.Popen([sys._base_executable, '-c', host_code, scratch, worker_code, str(marker)],
                                    cwd=Path(__file__).resolve().parent,
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            handles = []
            conn = None
            try:
                pid, port, token = json.loads(host.stdout.readline())
                self.assertEqual(pid, host.pid)
                conn = http.client.HTTPConnection('127.0.0.1', port, timeout=5)
                conn.request('POST', '/api/transcribe', body=WAV + bytes(1024), headers={
                    'Origin': f'http://127.0.0.1:{port}', 'X-Local-Token': token,
                    'X-Job-ID': str(uuid.uuid4()), 'X-Media-Extension': '.wav',
                })
                deadline = time.monotonic() + 10
                while not marker.exists() and host.poll() is None and time.monotonic() < deadline:
                    time.sleep(.05)
                self.assertTrue(marker.exists(), 'active worker did not start')
                files = list(root.glob('adaptive-transcribe-*/input.wav'))
                self.assertEqual(len(files), 1)
                folder = files[0].parent
                pids = json.loads(marker.read_text())
                self.assertEqual(len(set(pids)), 2)
                self.assertNotIn(host.pid, pids)
                for pid in pids:
                    handle = _winapi.OpenProcess(0x00100000, False, pid)
                    handles.append(handle)
                    self.assertEqual(_winapi.WaitForSingleObject(handle, 0), _winapi.WAIT_TIMEOUT)
                host.kill()
                self.assertNotEqual(host.wait(timeout=10), 0)
                for handle in handles:
                    self.assertEqual(_winapi.WaitForSingleObject(handle, 5000), _winapi.WAIT_OBJECT_0)
                deadline = time.monotonic() + 10
                while folder.exists() and time.monotonic() < deadline:
                    time.sleep(.05)
                self.assertFalse(folder.exists(), 'active worker material survived host exit')
                self.assertEqual(sentinel.read_text(), 'keep')
            finally:
                if conn is not None:
                    conn.close()
                if host.poll() is None:
                    host.kill()
                host.wait(timeout=10)
                host.stdout.close()
                for handle in handles:
                    _winapi.CloseHandle(handle)

    @unittest.skipUnless(os.name == 'posix' and (not sys.platform.startswith('linux')
                         or bool(os.environ.get('ADAPTIVE_TRANSCRIBE_CGROUP'))),
                         'POSIX HTTP worker ownership with delegated cgroup on Linux')
    def test_posix_http_abrupt_host_exit_cleans_active_worker(self):
        import fcntl
        import tempfile
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            worker_lock = root / 'worker.lock'
            child_lock = root / 'child.lock'
            child_ready = root / 'child.ready'
            ready = root / 'ready'
            sentinel = root / 'unrelated.txt'
            sentinel.write_text('keep')
            child_code = (
                'import fcntl,pathlib,sys,time; '
                'lock=open(sys.argv[1], "w"); fcntl.flock(lock, fcntl.LOCK_EX); '
                'pathlib.Path(sys.argv[2]).touch(); time.sleep(45)'
            )
            worker_code = (
                'import fcntl,pathlib,subprocess,sys,time; '
                'source=open(sys.argv[1], "rb"); assert source.read(4)==b"RIFF"; '
                'lock=open(sys.argv[2], "w"); fcntl.flock(lock, fcntl.LOCK_EX); '
                'subprocess.Popen([sys.executable,"-c",sys.argv[3],sys.argv[4],sys.argv[5]]); '
                'deadline=time.monotonic()+5; '
                '\nwhile not pathlib.Path(sys.argv[5]).exists() and time.monotonic()<deadline: time.sleep(.02)'
                '\nassert pathlib.Path(sys.argv[5]).exists(); pathlib.Path(sys.argv[6]).touch(); time.sleep(45)'
            )
            host_code = (
                'import os,sys,tempfile,json,local_server as module; '
                'tempfile.tempdir=sys.argv[1]; original=module.launch_worker; '
                'module.launch_worker=lambda command: original([sys.executable,"-c",sys.argv[2],command[2],*sys.argv[3:]]); '
                'server=module.LocalServer(("127.0.0.1",0),module.Handler); '
                'print(json.dumps([os.getpid(),server.server_port,server.token]),flush=True); '
                'server.serve_forever()'
            )
            host = subprocess.Popen([sys._base_executable, '-c', host_code, scratch,
                                     worker_code, str(worker_lock), child_code, str(child_lock),
                                     str(child_ready), str(ready)],
                                    cwd=Path(__file__).resolve().parent,
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            conn = None
            try:
                pid, port, token = json.loads(host.stdout.readline())
                self.assertEqual(pid, host.pid)
                conn = http.client.HTTPConnection('127.0.0.1', port, timeout=5)
                conn.request('POST', '/api/transcribe', body=WAV + bytes(1024), headers={
                    'Origin': f'http://127.0.0.1:{port}', 'X-Local-Token': token,
                    'X-Job-ID': str(uuid.uuid4()), 'X-Media-Extension': '.wav',
                })
                deadline = time.monotonic() + 10
                while not ready.exists() and host.poll() is None and time.monotonic() < deadline:
                    time.sleep(.02)
                self.assertTrue(ready.exists(), 'HTTP worker and descendant did not start')
                files = list(root.glob('adaptive-transcribe-*/input.wav'))
                self.assertEqual(len(files), 1)
                folder = files[0].parent
                with worker_lock.open() as worker, child_lock.open() as child:
                    for lock in (worker, child):
                        with self.assertRaises(BlockingIOError):
                            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    host.kill()
                    self.assertNotEqual(host.wait(timeout=5), 0)
                    deadline = time.monotonic() + 10
                    for lock in (worker, child):
                        while True:
                            try:
                                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                                break
                            except BlockingIOError:
                                if time.monotonic() >= deadline:
                                    self.fail('HTTP worker or descendant survived abrupt host exit')
                                time.sleep(.02)
                while folder.exists() and time.monotonic() < deadline:
                    time.sleep(.02)
                self.assertFalse(folder.exists(), 'HTTP material survived abrupt host exit')
                self.assertEqual(sentinel.read_text(), 'keep')
            finally:
                if conn is not None:
                    conn.close()
                if host.poll() is None:
                    host.kill()
                host.wait(timeout=5)
                host.stdout.close()

    @unittest.skipUnless(os.name == 'posix' and not sys.platform.startswith('linux'),
                         'non-Linux POSIX worker ownership')
    def test_posix_abrupt_host_exit_cleans_active_worker(self):
        import fcntl
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            worker_lock = root / 'worker.lock'
            child_lock = root / 'child.lock'
            child_ready = root / 'child.ready'
            ready = root / 'ready'
            sentinel = root / 'unrelated.txt'
            sentinel.write_text('keep')
            child_code = (
                'import fcntl,pathlib,sys,time; '
                'lock=open(sys.argv[1], "w"); fcntl.flock(lock, fcntl.LOCK_EX); '
                'pathlib.Path(sys.argv[2]).touch(); time.sleep(20)'
            )
            worker_code = (
                'import fcntl,pathlib,subprocess,sys,time; '
                'lock=open(sys.argv[1], "w"); fcntl.flock(lock, fcntl.LOCK_EX); '
                'subprocess.Popen([sys.executable,"-c",sys.argv[2],sys.argv[3],sys.argv[4]]); '
                'deadline=time.monotonic()+5; '
                '\nwhile not pathlib.Path(sys.argv[4]).exists() and time.monotonic()<deadline: time.sleep(.02)'
                '\nassert pathlib.Path(sys.argv[4]).exists(); pathlib.Path(sys.argv[5]).touch(); time.sleep(20)'
            )
            host_code = (
                'import sys,time; from local_server import launch_worker; '
                'worker=launch_worker([sys.executable,"-c",*sys.argv[1:]]); time.sleep(20)'
            )
            host = subprocess.Popen([sys._base_executable, '-c', host_code, worker_code,
                                     str(worker_lock), child_code, str(child_lock),
                                     str(child_ready), str(ready)],
                                    cwd=Path(__file__).resolve().parent,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                deadline = time.monotonic() + 10
                while not ready.exists() and host.poll() is None and time.monotonic() < deadline:
                    time.sleep(.02)
                self.assertTrue(ready.exists(), 'worker and descendant did not start')
                with worker_lock.open() as worker, child_lock.open() as child:
                    for lock in (worker, child):
                        with self.assertRaises(BlockingIOError):
                            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    host.kill()
                    self.assertNotEqual(host.wait(timeout=5), 0)
                    deadline = time.monotonic() + 5
                    for lock in (worker, child):
                        while True:
                            try:
                                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                                break
                            except BlockingIOError:
                                if time.monotonic() >= deadline:
                                    self.fail('worker or descendant survived abrupt host exit')
                                time.sleep(.02)
                self.assertEqual(sentinel.read_text(), 'keep')
            finally:
                if host.poll() is None:
                    host.kill()
                host.wait(timeout=5)

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS production worker sandbox')
    def test_macos_transcription_entry_denies_child_processes(self):
        import tempfile

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            proof = root / 'proof'
            # Exercise the same main() and launch_worker() entry points as HTTP.
            # Replace only inference with a synthetic workload so no model is downloaded.
            code = """
import errno, os, pathlib, resource, sys, threading
import transcribe_local
proof = pathlib.Path(sys.argv[1])
def synthetic(*args, **kwargs):
    for operation in (os.fork, lambda: os.posix_spawn('/usr/bin/true', ['true'], os.environ)):
        try:
            pid = operation()
        except OSError as exc:
            assert exc.errno == errno.EPERM, exc
        else:
            if pid == 0:
                os._exit(0)
            os.waitpid(pid, 0)
            raise AssertionError('child process was allowed')
    assert resource.getrlimit(resource.RLIMIT_CPU) == (14400, 14400)
    completed = []
    thread = threading.Thread(target=lambda: completed.append(True))
    thread.start()
    thread.join()
    assert completed == [True]
    proof.write_text('sandbox and thread checks passed')
    return proof
transcribe_local.transcribe = synthetic
sys.argv = ['transcribe_local.py', str(proof)]
transcribe_local.main()
"""
            command = [sys.executable, '-c',
                       'import sys; sys.path.insert(0, sys.argv.pop(1)); ' + code,
                       str(Path(__file__).resolve().parent), str(proof)]
            worker = launch_worker(command)
            try:
                self.assertEqual(worker.wait(timeout=10), 0)
                self.assertEqual(proof.read_text(), 'sandbox and thread checks passed')
            finally:
                worker.close()

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS signal-denial cleanup')
    def test_macos_cleanup_preserves_owned_group_when_signal_is_denied(self):
        import json
        import tempfile

        code = """
import ctypes, errno, json, pathlib, sys
from types import SimpleNamespace
from local_server import close_worker_job

lib = ctypes.CDLL('/usr/lib/libsandbox.dylib')
lib.sandbox_init.argtypes = [ctypes.c_char_p, ctypes.c_uint64, ctypes.POINTER(ctypes.c_char_p)]
lib.sandbox_init.restype = ctypes.c_int
error = ctypes.c_char_p()
profile = b'(version 1) (allow default) (deny signal)'
if lib.sandbox_init(profile, 0, ctypes.byref(error)):
    detail = error.value.decode('utf-8', errors='replace') if error.value else 'unknown error'
    raise RuntimeError('sandbox_init failed: ' + detail)

group = int(sys.argv[1])
process = SimpleNamespace(_transcription_group=group)
try:
    close_worker_job(process)
except PermissionError as exc:
    assert exc.errno == errno.EPERM, exc
    assert process._transcription_group == group
    pathlib.Path(sys.argv[2]).write_text(
        json.dumps({'errno': exc.errno, 'group_retained': process._transcription_group == group}),
        encoding='utf-8')
else:
    raise AssertionError('sandbox unexpectedly allowed process-group termination')
"""
        with tempfile.TemporaryDirectory() as directory:
            proof = Path(directory) / 'proof.json'
            target = subprocess.Popen(
                [sys.executable, '-c', 'import time; time.sleep(60)'],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, start_new_session=True,
            )
            try:
                command = [
                    sys.executable, '-c',
                    'import sys; sys.path.insert(0, sys.argv.pop(1)); ' + code,
                    str(Path(__file__).resolve().parent), str(target.pid), str(proof),
                ]
                result = subprocess.run(command, capture_output=True, text=True, timeout=10)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(
                    json.loads(proof.read_text(encoding='utf-8')),
                    {'errno': 1, 'group_retained': True},
                )
                self.assertIsNone(target.poll(), 'denied cleanup unexpectedly stopped the target')
            finally:
                if target.poll() is None:
                    target.kill()
                target.wait(timeout=5)

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS worker session cleanup')
    def test_macos_supervisor_retries_transient_signal_denial(self):
        self._check_macos_supervisor_retry(delayed=False)

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS worker session cleanup')
    def test_macos_supervisor_retries_after_close_timeout(self):
        self._check_macos_supervisor_retry(delayed=True)

    def _check_macos_supervisor_retry(self, *, delayed):
        import fcntl
        import signal
        import tempfile
        from local_server import close_worker_job

        wrapper = """
import errno, os, pathlib, runpy, signal, sys

gate = pathlib.Path(sys.argv.pop(1))

def deny_once(send):
    denied = False
    def wrapped(pid, sig):
        nonlocal denied
        if sig == signal.SIGKILL and (not denied or gate.exists()):
            denied = True
            print(send.__name__, file=sys.stderr, flush=True)
            raise PermissionError(errno.EPERM, 'injected transient denial')
        return send(pid, sig)
    return wrapped

os.kill = deny_once(os.kill)
os.killpg = deny_once(os.killpg)
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name='__main__')
"""
        with tempfile.TemporaryDirectory() as directory:
            lock_path = Path(directory) / 'worker.lock'
            ready = Path(directory) / 'ready'
            gate = Path(directory) / 'deny-signal'
            if delayed:
                gate.touch()
            code = (
                'import fcntl,pathlib,sys,time; '
                'lock=open(sys.argv[1], "w"); fcntl.flock(lock, fcntl.LOCK_EX); '
                'pathlib.Path(sys.argv[2]).touch(); time.sleep(60)'
            )
            real_popen = subprocess.Popen

            def wrapped_supervisor(command, **kwargs):
                kwargs['stderr'] = subprocess.PIPE
                return real_popen([*command[:2], '-c', wrapper, str(gate), *command[2:]], **kwargs)

            with patch('posix_worker.subprocess.Popen', side_effect=wrapped_supervisor):
                worker = launch_worker([sys.executable, '-c', code, str(lock_path), str(ready)])
            supervisor = worker._supervisor
            try:
                deadline = time.monotonic() + 5
                while not ready.exists() and time.monotonic() < deadline:
                    time.sleep(.02)
                self.assertTrue(ready.exists(), 'worker did not start')
                with lock_path.open() as lock:
                    with self.assertRaises(BlockingIOError):
                        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    if delayed:
                        with self.assertRaisesRegex(OSError, 'cleanup not confirmed'):
                            close_worker_job(worker)
                        self.assertIs(worker._transcription_supervisor, worker)
                        self.assertIsNone(supervisor.poll())
                        with self.assertRaises(BlockingIOError):
                            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        gate.unlink()
                    close_worker_job(worker)
                    self.assertIsNone(worker._transcription_supervisor)
                    self.assertEqual(supervisor.returncode, -signal.SIGKILL)
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            finally:
                if supervisor.poll() is None:
                    os.killpg(supervisor.pid, signal.SIGKILL)
                supervisor.wait(timeout=5)
                worker._reader.join(timeout=5)
                supervisor.stdin.close()
                supervisor.stdout.close()
                stderr = supervisor.stderr.read().decode(errors='replace')
                supervisor.stderr.close()
            self.assertIn('kill', stderr.splitlines())
            self.assertIn('killpg', stderr.splitlines())
            self.assertEqual(stderr.count('injected transient denial'), 2)

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS worker session cleanup')
    def test_macos_supervisor_signal_denial_retains_ownership(self):
        import fcntl
        import signal
        import tempfile
        from local_server import close_worker_job

        # Apply Seatbelt only to the actual supervisor and its child, leaving
        # this test process able to clean up the isolated group in finally.
        sandbox_wrapper = """
import ctypes, runpy, sys
lib = ctypes.CDLL('/usr/lib/libsandbox.dylib')
lib.sandbox_init.argtypes = [ctypes.c_char_p, ctypes.c_uint64, ctypes.POINTER(ctypes.c_char_p)]
lib.sandbox_init.restype = ctypes.c_int
error = ctypes.c_char_p()
if lib.sandbox_init(b'(version 1) (allow default) (deny signal)', 0, ctypes.byref(error)):
    raise RuntimeError(error.value)
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name='__main__')
"""
        with tempfile.TemporaryDirectory() as directory:
            lock_path = Path(directory) / 'worker.lock'
            ready = Path(directory) / 'ready'
            code = (
                'import fcntl,pathlib,sys,time; '
                'lock=open(sys.argv[1], "w"); fcntl.flock(lock, fcntl.LOCK_EX); '
                'pathlib.Path(sys.argv[2]).touch(); time.sleep(30)'
            )
            real_popen = subprocess.Popen

            def sandboxed_supervisor(command, **kwargs):
                kwargs['stderr'] = subprocess.PIPE
                return real_popen([*command[:2], '-c', sandbox_wrapper, *command[2:]], **kwargs)

            with patch('posix_worker.subprocess.Popen', side_effect=sandboxed_supervisor):
                worker = launch_worker([sys.executable, '-c', code, str(lock_path), str(ready)])
            supervisor = worker._supervisor
            try:
                deadline = time.monotonic() + 5
                while not ready.exists() and time.monotonic() < deadline:
                    time.sleep(.02)
                self.assertTrue(ready.exists(), 'sandboxed worker did not start')
                with lock_path.open() as lock:
                    with self.assertRaisesRegex(OSError, 'cleanup not confirmed'):
                        close_worker_job(worker)
                    self.assertIs(worker._transcription_supervisor, worker)
                    self.assertIsNone(supervisor.poll())
                    with self.assertRaises(BlockingIOError):
                        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            finally:
                if supervisor.poll() is None:
                    os.killpg(supervisor.pid, signal.SIGKILL)
                supervisor.wait(timeout=5)
                worker._reader.join(timeout=5)
                supervisor.stdin.close()
                supervisor.stdout.close()
                stderr = supervisor.stderr.read().decode(errors='replace')
                supervisor.stderr.close()
            self.assertIn('PermissionError: [Errno 1]', stderr)
            with lock_path.open() as lock:
                deadline = time.monotonic() + 5
                while True:
                    try:
                        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        break
                    except BlockingIOError:
                        if time.monotonic() >= deadline:
                            self.fail('isolated worker did not release its lock')
                        time.sleep(.02)

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS worker session cleanup')
    def test_posix_direct_worker_session_cleanup(self):
        import fcntl
        import tempfile
        from posix_worker import PosixWorker

        with tempfile.TemporaryDirectory() as directory:
            lock_path = Path(directory) / 'worker.lock'
            ready = Path(directory) / 'ready'
            code = (
                'import fcntl,os,pathlib,sys,time; os.setsid(); '
                'lock=open(sys.argv[1], "w"); fcntl.flock(lock, fcntl.LOCK_EX); '
                'pathlib.Path(sys.argv[2]).touch(); time.sleep(60)'
            )
            worker = PosixWorker([sys.executable, '-c', code, str(lock_path), str(ready)])
            try:
                deadline = time.monotonic() + 5
                while not ready.exists() and time.monotonic() < deadline:
                    time.sleep(.02)
                self.assertTrue(ready.exists())
                with lock_path.open() as lock:
                    with self.assertRaises(BlockingIOError):
                        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    worker.close()
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            finally:
                worker.close()

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS process-group diagnostic')
    def test_posix_setsid_escape_diagnostic(self):
        import fcntl
        import tempfile
        from posix_worker import PosixWorker

        with tempfile.TemporaryDirectory() as directory:
            lock_path = Path(directory) / 'child.lock'
            release = Path(directory) / 'release'
            ready = Path(directory) / 'ready'
            child = (
                'import fcntl,os,pathlib,sys,time; os.setsid(); '
                'lock=open(sys.argv[1], "w"); fcntl.flock(lock, fcntl.LOCK_EX); '
                'pathlib.Path(sys.argv[3]).touch(); deadline=time.monotonic()+12; '
                '\nwhile not pathlib.Path(sys.argv[2]).exists() and time.monotonic()<deadline: time.sleep(.02)'
            )
            parent_code = (
                'import pathlib,subprocess,sys,time; '
                'subprocess.Popen([sys.executable,"-c",sys.argv[1],sys.argv[2],sys.argv[3],sys.argv[4]]); '
                'deadline=time.monotonic()+5; '
                '\nwhile not pathlib.Path(sys.argv[4]).exists() and time.monotonic()<deadline: time.sleep(.02)'
                '\nassert pathlib.Path(sys.argv[4]).exists()'
            )
            worker = PosixWorker([sys.executable, '-c', parent_code, child,
                                  str(lock_path), str(release), str(ready)])
            try:
                self.assertEqual(worker.wait(timeout=8), 0)
                self.assertTrue(ready.exists(), 'escaped child did not acquire lock')
                with lock_path.open() as lock:
                    with self.assertRaises(BlockingIOError):
                        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    worker.close()
                    try:
                        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        print('POSIX_ESCAPE_DIAGNOSTIC: escaped child survived group cleanup', flush=True)
                    else:
                        print('POSIX_ESCAPE_DIAGNOSTIC: child lock released', flush=True)
            finally:
                release.touch()
                worker.close()
                deadline = time.monotonic() + 13
                if lock_path.exists():
                    with lock_path.open() as lock:
                        while True:
                            try:
                                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                                break
                            except BlockingIOError:
                                if time.monotonic() >= deadline:
                                    self.fail('bounded diagnostic child did not exit')
                                time.sleep(.02)

    @unittest.skipUnless(os.name == 'posix', 'POSIX process groups')
    def test_posix_group_cleanup_after_parent_exit(self):
        import fcntl
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / 'ready'
            lock_path = Path(directory) / 'child.lock'
            child = (
                'import fcntl,pathlib,sys,time; '
                'lock=open(sys.argv[1], "w"); fcntl.flock(lock, fcntl.LOCK_EX); '
                'pathlib.Path(sys.argv[2]).touch(); time.sleep(60)'
            )
            parent_code = (
                'import pathlib,subprocess,sys,time; '
                'subprocess.Popen([sys.executable,"-c",sys.argv[1],sys.argv[2],sys.argv[3]]); '
                'deadline=time.monotonic()+5; '
                '\nwhile not pathlib.Path(sys.argv[3]).exists() and time.monotonic()<deadline: time.sleep(.02)'
            )
            parent = launch_worker([sys.executable, '-c', parent_code, child, str(lock_path), str(marker)])
            try:
                self.assertEqual(parent.wait(timeout=10), 0)
                self.assertTrue(marker.exists(), 'descendant did not acquire lock')
                with lock_path.open() as lock:
                    with self.assertRaises(BlockingIOError):
                        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    stop_process_tree(parent)
                    deadline = time.monotonic() + 5
                    while True:
                        try:
                            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                            break
                        except BlockingIOError:
                            if time.monotonic() >= deadline:
                                self.fail('descendant survived group cleanup')
                            time.sleep(.02)
            finally:
                stop_process_tree(parent)
                parent.wait(timeout=10)

    @unittest.skipUnless(os.name == 'nt', 'Windows Job Objects')
    def test_job_owner_abrupt_exit_terminates_descendants(self):
        """A separately owned Job must die with its host, even without cleanup."""
        import tempfile
        import _winapi
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / 'ready.json'
            worker_code = (
                'import json,os,pathlib,subprocess,sys,time; '
                'child=subprocess.Popen([sys.executable,"-c","import time;time.sleep(45)"]); '
                'marker=pathlib.Path(sys.argv[1]); temporary=marker.with_suffix(".tmp"); '
                'temporary.write_text(json.dumps([os.getpid(),child.pid])); temporary.replace(marker); '
                'time.sleep(45)'
            )
            host_code = (
                'import sys,time; from local_server import launch_worker; '
                'worker=launch_worker([sys.executable,"-c",sys.argv[1],sys.argv[2]]); '
                'time.sleep(45)'
            )
            host = subprocess.Popen([sys._base_executable, '-c', host_code, worker_code, str(marker)],
                                    cwd=Path(__file__).resolve().parent)
            handles = []
            try:
                deadline = time.monotonic() + 10
                while not marker.exists() and host.poll() is None and time.monotonic() < deadline:
                    time.sleep(.05)
                self.assertTrue(marker.exists(), 'Job descendants did not start')
                pids = json.loads(marker.read_text())
                self.assertEqual(len(pids), 2)
                self.assertEqual(len(set(pids)), 2)
                self.assertNotIn(host.pid, pids)
                for pid in pids:
                    handle = _winapi.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE only
                    handles.append(handle)
                    self.assertEqual(_winapi.WaitForSingleObject(handle, 0), _winapi.WAIT_TIMEOUT)
                host.kill()
                self.assertNotEqual(host.wait(timeout=10), 0)
                for handle in handles:
                    self.assertEqual(_winapi.WaitForSingleObject(handle, 5000), _winapi.WAIT_OBJECT_0,
                                     'Job descendant survived abrupt host termination')
            finally:
                if host.poll() is None:
                    host.kill()
                host.wait(timeout=10)
                for handle in handles:
                    _winapi.CloseHandle(handle)

    @unittest.skipUnless(os.name == 'nt', 'Windows Job Objects')
    def test_job_cpu_time_limit_terminates_worker(self):
        from windows_job import attach_job, close_job, resume_process
        process = subprocess.Popen([sys._base_executable, '-c', 'while True: pass'],
                                   creationflags=0x00000004)
        handle = None
        try:
            handle = attach_job(process, user_cpu_seconds=1)
            resume_process(process)
            self.assertNotEqual(process.wait(timeout=15), 0)
        finally:
            close_job(handle)
            if process.poll() is None:
                process.kill()
            process.wait(timeout=10)

    @unittest.skipUnless(os.name == 'nt', 'Windows Job Objects')
    def test_job_resource_limits(self):
        from windows_job import attach_job, close_job, resume_process
        cases = [
            ('memory', 'try:\n bytearray(256 * 1024**2)\nexcept MemoryError:\n raise SystemExit(42)', 128 * 1024**2, 8),
            ('process', 'import subprocess,sys\ntry:\n subprocess.run([sys.executable, "-c", "pass"], check=True)\nexcept OSError:\n raise SystemExit(42)', 512 * 1024**2, 1),
        ]
        for name, program, memory, count in cases:
            with self.subTest(limit=name):
                process = subprocess.Popen([sys._base_executable, '-c', program],
                                           creationflags=0x00000004, stderr=subprocess.PIPE)
                handle = None
                try:
                    handle = attach_job(process, memory_bytes=memory, active_processes=count)
                    resume_process(process)
                    _, error = process.communicate(timeout=15)
                    self.assertEqual(process.returncode, 42, error)
                finally:
                    close_job(handle)
                    if process.poll() is None:
                        process.kill()
                    process.communicate(timeout=10)
        worker = launch_worker([sys.executable, '-c', 'pass'])
        try:
            worker.communicate(timeout=10)
            self.assertEqual(worker.returncode, 0)
        finally:
            stop_process_tree(worker)

    @unittest.skipUnless(os.name == 'nt', 'Windows Job Objects')
    def test_orphan_descendant_is_killed_after_parent_exit(self):
        """Job lifetime includes children when their launching parent already exited."""
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / 'orphan.pid'
            program = (
                'import subprocess,sys,pathlib; '
                'child=subprocess.Popen([sys.executable,"-c","import time;time.sleep(60)"]); '
                'pathlib.Path(sys.argv[1]).write_text(str(child.pid))'
            )
            parent = launch_worker([sys.executable, '-c', program, str(marker)])
            child_pid = None
            try:
                parent.wait(timeout=10)
                self.assertTrue(marker.exists(), 'parent did not spawn a descendant')
                child_pid = int(marker.read_text())
                before = subprocess.run(['tasklist', '/FI', f'PID eq {child_pid}', '/FO', 'CSV', '/NH'],
                                        capture_output=True, text=True, timeout=10)
                self.assertIn(f'"{child_pid}"', before.stdout, 'descendant exited before cleanup')
                stop_process_tree(parent)
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    result = subprocess.run(['tasklist', '/FI', f'PID eq {child_pid}', '/FO', 'CSV', '/NH'],
                                            capture_output=True, text=True, timeout=10)
                    if f'"{child_pid}"' not in result.stdout:
                        break
                    time.sleep(.05)
                self.assertNotIn(f'"{child_pid}"', result.stdout, 'orphan descendant survived cleanup')
            finally:
                stop_process_tree(parent)
                parent.stderr.close()

    @unittest.skipUnless(os.name == 'nt', 'Windows process-tree termination')
    def test_cancel_terminates_descendant_process(self):
        """A real child that starts a grandchild must leave neither running."""
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / 'descendant.pid'
            program = (
                'import subprocess,sys,time,pathlib; '
                'child=subprocess.Popen([sys.executable,"-c","import time;time.sleep(60)"]); '
                'pathlib.Path(sys.argv[1]).write_text(str(child.pid)); '
                'time.sleep(60)'
            )
            parent = subprocess.Popen([sys.executable, '-c', program, str(marker)],
                                      creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
            try:
                deadline = time.monotonic() + 10
                while (not marker.exists() or not marker.read_text().strip()) and time.monotonic() < deadline:
                    time.sleep(.05)
                self.assertTrue(marker.exists() and marker.read_text().strip(), 'descendant did not start')
                descendant_pid = int(marker.read_text())
                stop_process_tree(parent)
                parent.wait(timeout=10)
                inspected = subprocess.run(['tasklist', '/FI', f'PID eq {descendant_pid}', '/FO', 'CSV', '/NH'],
                                           capture_output=True, text=True, timeout=10)
                self.assertNotIn(f'"{descendant_pid}"', inspected.stdout,
                                 'descendant survived cancellation')
            finally:
                if parent.poll() is None:
                    stop_process_tree(parent)
                    parent.wait(timeout=10)

    @unittest.skipUnless(os.name == 'nt', 'Windows process-tree counters')
    def test_resource_sampler_includes_real_descendant(self):
        from real_whisper_resource_smoke import descendant_pids, sample_process_tree

        with __import__('tempfile').TemporaryDirectory() as directory:
            marker = Path(directory) / 'child.pid'
            program = (
                'import subprocess,sys,time,pathlib; '
                'child=subprocess.Popen([sys.executable,"-c","import time;time.sleep(30)"]); '
                'pathlib.Path(sys.argv[1]).write_text(str(child.pid)); '
                'time.sleep(30)'
            )
            parent = subprocess.Popen([sys.executable, '-c', program, str(marker)],
                                      creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
            try:
                deadline = time.monotonic() + 10
                while (not marker.exists() or not marker.read_text().strip()) and time.monotonic() < deadline:
                    time.sleep(.05)
                self.assertTrue(marker.exists() and marker.read_text().strip(), 'child did not start')
                descendant_pid = int(marker.read_text())
                self.assertIn(descendant_pid, descendant_pids(parent.pid))
                usage = {}
                memory, count = sample_process_tree(parent.pid, usage)
                self.assertGreaterEqual(count, 2)
                self.assertGreater(memory, 0)
                self.assertIn(descendant_pid, usage)
            finally:
                stop_process_tree(parent)
                parent.wait(timeout=10)

    @classmethod
    def setUpClass(cls):
        cls.server = LocalServer(('127.0.0.1', 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.origin = f'http://127.0.0.1:{cls.server.server_port}'

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(5)

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)
        conn.request(method, path, body=body, headers={'Host': f'127.0.0.1:{self.server.server_port}', **(headers or {})})
        response = conn.getresponse()
        data = response.read()
        conn.close()
        return response.status, data

    def auth(self, job_id=None):
        return {'X-Local-Token': self.server.token, 'Origin': self.origin,
                'X-Job-ID': job_id or str(uuid.uuid4()),
                'X-Media-Extension': '.wav', 'Content-Type': 'application/octet-stream'}

    def setUp(self):
        # The HTTP response can reach the client before the handler's finally
        # releases the shared server slot. Detect a leak after a bounded wait.
        self.wait_for_available_slot()

    def wait_for_available_slot(self):
        deadline = time.monotonic() + 5
        while self.server.active is not None and time.monotonic() < deadline:
            time.sleep(.02)
        self.assertIsNone(self.server.active, 'job slot was not released')

    def test_semantic_search_authorization_and_results(self):
        path = '/api/semantic-search'
        headers = {**self.auth(), 'Content-Type': 'application/json'}
        payload = json.dumps({'query': 'heat', 'material': 'metal\n\nplants'})
        self.assertEqual(self.request('POST', path, payload)[0], 403)
        self.assertEqual(self.request('POST', path, payload, headers)[0], 503)
        with patch.object(self.server, 'semantic_embedder', lambda texts: [[1, 0], [1, 0], [0, 1]]):
            for key, value in [('Origin', 'https://evil.example'), ('Host', 'evil.example'), ('X-Local-Token', 'bad')]:
                self.assertEqual(self.request('POST', path, payload, {**headers, key: value})[0], 403)
            self.assertEqual(self.request('POST', path, '{}', headers)[0], 400)
            self.assertEqual(self.request('POST', path, 'not json', headers)[0], 400)
            self.assertEqual(self.request('POST', path, payload, {**headers, 'Content-Type': 'text/plain'})[0], 415)
            status, data = self.request('POST', path, payload, headers)
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(data)['results'], [{'text': 'metal', 'score': 1.0}])
            with self.server.semantic_lock:
                self.assertEqual(self.request('POST', path, payload, headers)[0], 409)
        self.assertFalse(self.server.semantic_lock.locked())

    def test_session_requires_same_origin_navigation(self):
        self.assertEqual(self.request('GET', '/api/session')[0], 403)
        self.assertEqual(self.request('GET', '/api/session', headers={'Referer': self.origin + '/index.html'})[0], 200)
        self.assertEqual(self.request('GET', '/api/session', headers={'Referer': self.origin + '/', 'Sec-Fetch-Site': 'cross-site'})[0], 403)

    def test_rejects_foreign_host_origin_and_token(self):
        self.assertEqual(self.request('POST', '/api/transcribe', WAV, {**self.auth(), 'Host': 'evil.example'})[0], 403)
        self.assertEqual(self.request('POST', '/api/transcribe', WAV, {**self.auth(), 'Origin': 'https://evil.example'})[0], 403)
        self.assertEqual(self.request('POST', '/api/transcribe', WAV, {**self.auth(), 'X-Local-Token': 'no'})[0], 403)

    def test_legacy_export_is_opt_in_and_static_only(self):
        host = f'localhost:{self.server.server_port}'
        self.assertEqual(self.request('GET', '/', headers={'Host': host})[0], 403)
        self.server.legacy_export = True
        try:
            for method in ('GET', 'HEAD'):
                self.assertEqual(self.request(method, '/', headers={'Host': host})[0], 200)
                self.assertEqual(self.request(method, '/README.md', headers={'Host': host})[0], 404)
                self.assertEqual(self.request(method, '/api/session', headers={'Host': host, 'Referer': self.origin + '/'})[0], 403)
                self.assertEqual(self.request(method, '/', headers={'Host': 'evil.example'})[0], 403)
            self.assertEqual(self.request('POST', '/api/transcribe', WAV, {**self.auth(), 'Host': host})[0], 403)
            self.assertEqual(self.request('DELETE', '/api/transcribe', headers={**self.auth(), 'Host': host})[0], 403)
        finally:
            self.server.legacy_export = False

    def test_static_paths_are_allowlisted(self):
        for method in ('GET', 'HEAD'):
            self.assertEqual(self.request(method, '/index.html')[0], 200)
            self.assertEqual(self.request(method, '/index.html', headers={'Host': 'evil.example'})[0], 403)
            for path in ('/.git/config', '/README.md', '/tools/local_server.py', '/src/../README.md',
                         '/src/%2e%2e/README.md', '/src/%252e%252e/README.md', '/src/app.js/../../README.md'):
                with self.subTest(method=method, path=path):
                    self.assertEqual(self.request(method, path)[0], 404)
        self.assertEqual(self.request('HEAD', '/api/session', headers={'Referer': self.origin + '/'})[0], 405)

    def test_invalid_media_and_uuid(self):
        self.assertEqual(self.request('POST', '/api/transcribe', WAV, {**self.auth(), 'X-Job-ID': 'bad'})[0], 400)
        self.assertEqual(self.request('POST', '/api/transcribe', WAV, {**self.auth(), 'X-Media-Extension': '.exe'})[0], 413)
        self.assertEqual(self.request('POST', '/api/transcribe', b'not wave', self.auth())[0], 415)

    def test_request_extension_cannot_control_worker_paths(self):
        from pathlib import Path

        class FakeProcess:
            returncode = 0

            def communicate(self, timeout=None):
                return b'', b''

        for ext in ('../input.wav', '.wav/../evil', '--model', '.wav:evil'):
            with self.subTest(ext=ext), patch('local_server.launch_worker') as launch:
                self.assertEqual(self.request('POST', '/api/transcribe', WAV,
                    {**self.auth(), 'X-Media-Extension': ext})[0], 413)
                launch.assert_not_called()
        for ext, header in (('.mp3', b'ID3'), ('.wav', WAV), ('.m4a', b'0000ftyp'),
                            ('.mp4', b'0000ftyp'), ('.webm', bytes([26, 69, 223, 163]))):
            with self.subTest(ext=ext):
                paths = []

                def launch(command, **kwargs):
                    source = Path(command[2])
                    target = Path(command[4])
                    self.assertEqual(source.name, 'input' + ext)
                    self.assertEqual(source.parent, target.parent)
                    self.assertEqual(target.name, 'output.srt')
                    self.assertEqual(source.read_bytes(), header)
                    paths.append(source.parent)
                    target.write_text('1\n00:00:00,000 --> 00:00:01,000\ntext\n', encoding='utf-8')
                    return FakeProcess()

                with patch('local_server.launch_worker', side_effect=launch):
                    self.assertEqual(self.request('POST', '/api/transcribe', header,
                        {**self.auth(), 'X-Media-Extension': ext})[0], 200)
                self.wait_for_available_slot()
                self.assertEqual(len(paths), 1)
                self.assertFalse(paths[0].exists())

    def test_incomplete_body_releases_slot(self):
        headers = self.auth()
        conn = socket.create_connection(('127.0.0.1', self.server.server_port), timeout=5)
        try:
            payload = (f'POST /api/transcribe HTTP/1.1\r\nHost: 127.0.0.1:{self.server.server_port}\r\n'
                       f'Origin: {self.origin}\r\nX-Local-Token: {headers["X-Local-Token"]}\r\n'
                       f'X-Job-ID: {headers["X-Job-ID"]}\r\nX-Media-Extension: .wav\r\n'
                       'Content-Length: 100\r\nConnection: close\r\n\r\n').encode() + WAV
            conn.sendall(payload)
            conn.shutdown(socket.SHUT_WR)
            response = conn.recv(4096)
            self.assertIn(b'400', response.split(b'\r\n', 1)[0])
        finally:
            conn.close()
        for _ in range(100):
            if self.server.active is None:
                break
            time.sleep(.01)
        self.assertIsNone(self.server.active)

    def test_slow_upload_can_be_cancelled_before_worker_launch(self):
        headers = self.auth()
        conn = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)
        try:
            with patch('local_server.launch_worker') as launch:
                conn.request('POST', '/api/transcribe', body=WAV,
                             headers={**headers, 'Content-Length': '65536'})
                deadline = time.monotonic() + 5
                while self.server.active is None and time.monotonic() < deadline:
                    time.sleep(.02)
                self.assertIsNotNone(self.server.active)
                for _ in range(5):
                    conn.send(b'\x00' * 128)
                    time.sleep(.1)
                self.assertEqual(self.request('DELETE', '/api/transcribe', headers=headers)[0], 200)
                self.assertEqual(conn.getresponse().status, 409)
                self.wait_for_available_slot()
                launch.assert_not_called()
        finally:
            conn.close()

    def test_slow_upload_has_absolute_deadline(self):
        import tempfile
        original = tempfile.TemporaryDirectory
        folders = []
        created = threading.Event()

        def directory(*args, **kwargs):
            folder = original(*args, **kwargs)
            folders.append(Path(folder.name))
            created.set()
            return folder

        conn = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)
        try:
            with patch('local_server.MAX_UPLOAD_SECONDS', 1.5), patch('local_server.tempfile.TemporaryDirectory', side_effect=directory), patch('local_server.launch_worker') as launch:
                conn.request('POST', '/api/transcribe', body=WAV,
                             headers={**self.auth(), 'Content-Length': '65536'})
                self.assertTrue(created.wait(5))
                self.assertTrue(folders[0].is_dir())
                started = time.monotonic()
                for _ in range(8):
                    conn.send(b'\x00' * 128)
                    time.sleep(.1)
                self.assertEqual(conn.getresponse().status, 408)
                self.assertLess(time.monotonic() - started, 3)
                self.wait_for_available_slot()
                self.assertFalse(folders[0].exists())
                launch.assert_not_called()
        finally:
            conn.close()

    def test_server_close_signals_active_job(self):
        class FakeProcess:
            def __init__(self):
                self.terminated = False

            def poll(self):
                return None

            def terminate(self):
                self.terminated = True

        isolated = LocalServer(('127.0.0.1', 0), Handler)
        process = FakeProcess()
        cancel = threading.Event()
        isolated.active = {'cancel': cancel, 'process': process}
        isolated.server_close()
        self.assertTrue(cancel.is_set())
        self.assertTrue(process.terminated)

    def test_server_close_retains_failed_active_worker(self):
        from unittest.mock import Mock
        isolated = LocalServer(('127.0.0.1', 0), Handler)
        process = Mock()
        cancel = threading.Event()
        isolated.active = {'cancel': cancel, 'process': process}
        with patch('local_server.stop_process_tree', side_effect=PermissionError), patch('builtins.print'):
            isolated.server_close()
        self.assertTrue(cancel.is_set())
        self.assertTrue(isolated.recovery_required)
        self.assertIs(isolated.recovery_process, process)
        with patch('local_server.stop_process_tree') as stop:
            isolated.server_close()
        stop.assert_called_once_with(process)
        process.communicate.assert_not_called()
        isolated.active = None
        with patch('local_server.stop_process_tree') as stop:
            isolated.server_close()
        stop.assert_called_once_with(process)
        process.communicate.assert_called_once_with(timeout=10)
        self.assertIsNone(isolated.recovery_process)

    def test_real_child_cancel_cleanup_and_next_job(self):
        """Exercise a real OS child, not a mock Whisper process."""
        started = threading.Event()
        captured = {}
        result = {}
        job_id = str(uuid.uuid4())
        original_popen = subprocess.Popen

        def launch(command, **kwargs):
            captured['folder'] = Path(command[command.index('--output') + 1]).parent
            process = original_popen(
                [sys.executable, '-c', 'import time; time.sleep(60)'],
                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
            )
            captured['process'] = process
            started.set()
            return process

        def upload():
            result['response'] = self.request('POST', '/api/transcribe', WAV, self.auth(job_id))

        with patch('local_server.launch_worker', side_effect=launch):
            worker = threading.Thread(target=upload)
            worker.start()
            try:
                self.assertTrue(started.wait(20), 'real child did not start')
                self.assertEqual(self.request('POST', '/api/transcribe', WAV, self.auth())[0], 409)
                status, _ = self.request('DELETE', '/api/transcribe', headers=self.auth(job_id))
                self.assertEqual(status, 200)
                worker.join(8)
                self.assertFalse(worker.is_alive(), 'cancelled request did not finish')
                self.assertEqual(result['response'][0], 409)
                self.assertIsNotNone(captured['process'].poll(), 'cancelled child is still running')
                deadline = time.monotonic() + 5
                while captured['folder'].exists() and time.monotonic() < deadline:
                    time.sleep(.02)
                self.assertFalse(captured['folder'].exists(), 'temporary media not cleaned')
            finally:
                if 'process' in captured and captured['process'].poll() is None:
                    captured['process'].kill()
                    captured['process'].wait(timeout=5)
                worker.join(8)
        self.wait_for_available_slot()
        class QuickProcess:
            returncode = 0

            def communicate(self, timeout=None):
                return b'', b''

        def next_launch(command, **kwargs):
            Path(command[command.index('--output') + 1]).write_text(
                '1\n00:00:00,000 --> 00:00:01,000\n再次轉錄\n', encoding='utf-8')
            return QuickProcess()

        with patch('local_server.launch_worker', side_effect=next_launch):
            status, body = self.request('POST', '/api/transcribe', WAV, self.auth())
        self.assertEqual(status, 200)
        self.assertIn('再次轉錄', json.loads(body)['srt'])

    def test_cancel_before_post_is_bounded_and_prevents_launch(self):
        job_id = str(uuid.uuid4())
        self.assertEqual(self.request('DELETE', '/api/transcribe', headers=self.auth(job_id))[0], 200)
        with patch('local_server.launch_worker') as launch:
            status, _ = self.request('POST', '/api/transcribe', WAV, self.auth(job_id))
        self.assertEqual(status, 409)
        launch.assert_not_called()

    def test_repeated_real_child_cancel_and_recovery(self):
        """Repeated cancellation must free the same server's job slot every time."""
        original_popen = subprocess.Popen

        for cycle in range(3):
            with self.subTest(cycle=cycle):
                started = threading.Event()
                captured = {}
                result = {}
                job_id = str(uuid.uuid4())

                def launch(command, **kwargs):
                    captured['folder'] = Path(command[command.index('--output') + 1]).parent
                    process = original_popen(
                        [sys.executable, '-c', 'import time; time.sleep(60)'],
                        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                    )
                    captured['process'] = process
                    started.set()
                    return process

                def upload():
                    result['response'] = self.request('POST', '/api/transcribe', WAV, self.auth(job_id))

                worker = threading.Thread(target=upload)
                with patch('local_server.launch_worker', side_effect=launch):
                    worker.start()
                    try:
                        self.assertTrue(started.wait(10), 'child did not start')
                        self.assertEqual(self.request('POST', '/api/transcribe', WAV, self.auth())[0], 409)
                        self.assertEqual(self.request('DELETE', '/api/transcribe', headers=self.auth(job_id))[0], 200)
                        worker.join(8)
                        self.assertFalse(worker.is_alive(), 'cancelled request is still running')
                        self.assertEqual(result['response'][0], 409)
                        self.assertIsNotNone(captured['process'].poll(), 'child survived cancellation')
                        deadline = time.monotonic() + 5
                        while captured['folder'].exists() and time.monotonic() < deadline:
                            time.sleep(.02)
                        self.assertFalse(captured['folder'].exists(), 'temporary folder survived')
                        self.wait_for_available_slot()
                    finally:
                        if 'process' in captured and captured['process'].poll() is None:
                            captured['process'].kill()
                            captured['process'].wait(timeout=5)
                        worker.join(8)

        class QuickProcess:
            returncode = 0

            def communicate(self, timeout=None):
                return b'', b''

        def recover(command, **kwargs):
            Path(command[command.index('--output') + 1]).write_text(
                '1\n00:00:00,000 --> 00:00:01,000\n恢復成功\n', encoding='utf-8')
            return QuickProcess()

        with patch('local_server.launch_worker', side_effect=recover):
            status, body = self.request('POST', '/api/transcribe', WAV, self.auth())
        self.assertEqual(status, 200)
        self.assertIn('恢復成功', json.loads(body)['srt'])
        deadline = time.monotonic() + 5
        while self.server.active is not None and time.monotonic() < deadline:
            time.sleep(.02)
        self.assertIsNone(self.server.active)

    def test_transcription_limit_releases_slot_and_temp_folder(self):
        from transcribe_local import LIMIT_EXIT_CODE
        folders = []

        from types import SimpleNamespace

        def launch(command):
            folders.append(Path(command[command.index('--output') + 1]).parent)
            return SimpleNamespace(returncode=LIMIT_EXIT_CODE, communicate=lambda **kwargs: (b'', b''))

        with patch('local_server.launch_worker', side_effect=launch):
            status, _ = self.request('POST', '/api/transcribe', WAV, self.auth())
        self.assertEqual(status, 413)
        self.wait_for_available_slot()
        self.assertEqual(len(folders), 1)
        self.assertFalse(folders[0].exists())

    def test_real_worker_timeout_cleanup_and_recovery(self):
        captured = {}

        def launch(command):
            captured['folder'] = Path(command[command.index('--output') + 1]).parent
            process = launch_worker([sys.executable, '-c', 'import time; time.sleep(60)'])
            captured['process'] = process
            communicate = process.communicate
            process.communicate = lambda timeout=None: communicate(timeout=.1 if timeout == 1800 else timeout)
            return process

        try:
            with patch('local_server.launch_worker', side_effect=launch):
                status, body = self.request('POST', '/api/transcribe', WAV, self.auth())
            self.assertEqual(status, 504)
            self.assertEqual(json.loads(body)['error'], '轉錄逾時，已終止')
            self.wait_for_available_slot()
            self.assertIsNotNone(captured['process'].poll())
            self.assertFalse(captured['folder'].exists())
            self.assertFalse(self.server.recovery_required)
            self.assertEqual(self.request('POST', '/api/transcribe', b'bad', self.auth())[0], 415)
        finally:
            process = captured.get('process')
            if process is not None:
                stop_process_tree(process)
                process.communicate(timeout=10)

    def test_http_shutdown_interrupts_stalled_upload(self):
        import tempfile
        isolated = LocalServer(('127.0.0.1', 0), Handler)
        serving = threading.Thread(target=isolated.serve_forever, daemon=True)
        serving.start()
        created = threading.Event()
        folders = []
        original = tempfile.TemporaryDirectory

        def directory(*args, **kwargs):
            folder = original(*args, **kwargs)
            folders.append(Path(folder.name))
            created.set()
            return folder

        conn = http.client.HTTPConnection('127.0.0.1', isolated.server_port, timeout=5)
        try:
            with patch('local_server.tempfile.TemporaryDirectory', side_effect=directory), patch('local_server.launch_worker') as launch:
                conn.request('POST', '/api/transcribe', body=WAV, headers={
                    'Origin': f'http://127.0.0.1:{isolated.server_port}',
                    'X-Local-Token': isolated.token, 'X-Job-ID': str(uuid.uuid4()),
                    'X-Media-Extension': '.wav', 'Content-Length': '65536',
                })
                self.assertTrue(created.wait(5))
                self.assertTrue(folders[0].is_dir())
                isolated.shutdown()
                started = time.monotonic()
                isolated.server_close()
                self.assertLess(time.monotonic() - started, 5)
                self.assertIsNone(isolated.active)
                self.assertFalse(folders[0].exists())
                launch.assert_not_called()
                self.assertEqual(conn.getresponse().status, 409)
        finally:
            conn.close()
            isolated.shutdown()
            isolated.server_close()
            serving.join(5)

    def test_http_shutdown_releases_active_worker_and_temp_folder(self):
        isolated = LocalServer(('127.0.0.1', 0), Handler)
        serving = threading.Thread(target=isolated.serve_forever, daemon=True)
        serving.start()
        started = threading.Event()
        captured = {}
        result = {}

        def launch(command):
            captured['folder'] = Path(command[command.index('--output') + 1]).parent
            process = launch_worker([sys.executable, '-c', 'import time; time.sleep(60)'])
            captured['process'] = process
            started.set()
            return process

        def upload():
            conn = http.client.HTTPConnection('127.0.0.1', isolated.server_port, timeout=10)
            try:
                conn.request('POST', '/api/transcribe', body=WAV, headers={
                    'Origin': f'http://127.0.0.1:{isolated.server_port}',
                    'X-Local-Token': isolated.token, 'X-Job-ID': str(uuid.uuid4()),
                    'X-Media-Extension': '.wav', 'Content-Type': 'application/octet-stream',
                })
                response = conn.getresponse()
                result['status'] = response.status
                response.read()
            except OSError as error:
                result['error'] = error
            finally:
                conn.close()

        worker = threading.Thread(target=upload, daemon=True)
        with patch('local_server.launch_worker', side_effect=launch):
            worker.start()
            try:
                self.assertTrue(started.wait(10), 'worker did not start')
                self.assertTrue(captured['folder'].is_dir())
                isolated.shutdown()
                isolated.server_close()
                # Closing the service must include the active handler's cleanup.
                self.assertIsNone(isolated.active)
                self.assertFalse(captured['folder'].exists())
                self.assertIsNotNone(captured['process'].poll())
                worker.join(10)
                self.assertFalse(worker.is_alive())
                self.assertEqual(result.get('status'), 409, result)
            finally:
                isolated.shutdown()
                isolated.server_close()
                serving.join(5)
                worker.join(10)
                if 'process' in captured:
                    stop_process_tree(captured['process'])
                    captured['process'].wait(timeout=10)

    def test_real_worker_failed_stop_recovered_on_shutdown(self):
        isolated = LocalServer(('127.0.0.1', 0), Handler)
        process = launch_worker([sys.executable, '-c', 'import time; time.sleep(60)'])
        try:
            isolated.recovery_required = True
            isolated.recovery_process = process
            with patch('local_server.stop_process_tree', side_effect=PermissionError):
                isolated.server_close()
            self.assertIs(isolated.recovery_process, process)
            self.assertIsNone(process.poll())
            isolated.server_close()
            self.assertIsNone(isolated.recovery_process)
            self.assertIsNotNone(process.poll())
        finally:
            stop_process_tree(process)
            process.wait(timeout=10)
            isolated.server_close()

    def test_cleanup_failure_preserves_group(self):
        from types import SimpleNamespace
        from local_server import close_worker_job
        process = SimpleNamespace(_transcription_group=12345)
        with patch('local_server.signal.SIGKILL', 9, create=True), patch(
                'local_server.os.killpg', create=True, side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                close_worker_job(process)
        self.assertEqual(process._transcription_group, 12345)
        with patch('local_server.signal.SIGKILL', 9, create=True), patch('local_server.os.killpg', create=True):
            close_worker_job(process)
        self.assertIsNone(process._transcription_group)

    def test_cleanup_failure_blocks_next_request(self):
        from unittest.mock import Mock
        process = Mock(spec=['communicate', 'returncode'])
        process.communicate.return_value = (b'', b'')
        process.returncode = 0
        try:
            with patch('local_server.launch_worker', return_value=process) as launch, patch(
                    'local_server.close_worker_job', side_effect=PermissionError):
                self.assertEqual(self.request('POST', '/api/transcribe', WAV, self.auth())[0], 500)
                self.wait_for_available_slot()
                self.assertTrue(self.server.recovery_required)
                self.assertIs(self.server.recovery_process, process)
                self.assertEqual(self.request('POST', '/api/transcribe', WAV, self.auth())[0], 503)
                launch.assert_called_once()
        finally:
            with self.server.lock:
                self.server.recovery_required = False
                self.server.recovery_process = None

    def test_timeout_recovery_wait_is_bounded(self):
        from unittest.mock import Mock
        process = Mock(spec=['communicate', 'kill', 'returncode'])
        process.communicate.side_effect = subprocess.TimeoutExpired('synthetic', 1)
        try:
            with patch('local_server.launch_worker', return_value=process) as launch, patch('local_server.stop_process_tree'):
                status, body = self.request('POST', '/api/transcribe', WAV, self.auth())
                self.assertEqual(status, 504)
                self.assertIn('未能確認', json.loads(body)['error'])
                self.wait_for_available_slot()
                self.assertEqual(self.request('POST', '/api/transcribe', WAV, self.auth())[0], 503)
                launch.assert_called_once()
            self.assertEqual([call.kwargs['timeout'] for call in process.communicate.call_args_list], [1800, 10])
        finally:
            with self.server.lock:
                self.server.recovery_required = False
                self.server.recovery_process = None

    def test_success_mock_transcription_and_cleanup(self):
        class FakeProcess:
            returncode = 0

            def communicate(self, timeout=None):
                return b'', b''

        def fake_launch(command, **_kwargs):
            output = command[command.index('--output') + 1]
            from pathlib import Path
            Path(output).write_text('1\n00:00:00,000 --> 00:00:01,000\n合成教材\n', encoding='utf-8')
            return FakeProcess()

        try:
            for batched in (False, True):
                with self.subTest(batched=batched):
                    self.server.batched = batched
                    with patch('local_server.launch_worker', side_effect=fake_launch) as launch:
                        status, body = self.request('POST', '/api/transcribe', WAV, {
                            **self.auth(), 'X-Batched': 'true',
                        })
                    self.assertEqual(status, 200)
                    self.assertIn('合成教材', json.loads(body)['srt'])
                    self.assertEqual('--batched' in launch.call_args.args[0], batched)
                    self.wait_for_available_slot()
        finally:
            self.server.batched = False


if __name__ == '__main__':
    unittest.main()
