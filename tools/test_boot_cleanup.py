"""Synthetic cross-boot cleanup tests; never use the real user state directory."""

import os
import re
import select
import subprocess
import time
import urllib.request
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from boot_cleanup import boot_id, prepare_storage, register_job
from local_server import transcription_directory


@unittest.skipUnless(sys.platform == 'win32', 'Windows boot identity')
class WindowsBootIdentityTests(unittest.TestCase):
    def test_boot_identity_is_stable_across_processes(self):
        first = boot_id()
        self.assertNotEqual(uuid.UUID(first).int, 0)
        self.assertEqual(first, boot_id())
        result = subprocess.check_output(
            [sys._base_executable, '-c', 'from boot_cleanup import boot_id; print(boot_id())'],
            cwd=Path(__file__).resolve().parent, text=True, timeout=10)
        self.assertEqual(first, result.strip())


@unittest.skipUnless(sys.platform.startswith('linux') or sys.platform == 'darwin',
                     'POSIX boot storage')
class BootCleanupTests(unittest.TestCase):
    def test_previous_boot_cleanup_preserves_current_and_unknown_data(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch) / 'state'
            old_id, current_id = str(uuid.uuid4()), str(uuid.uuid4())
            old = prepare_storage(root, old_id)
            stale = old / 'adaptive-transcribe-stale'
            stale.mkdir(mode=0o700)
            register_job(stale)
            (stale / 'input.wav').write_bytes(b'synthetic material')
            unknown = old / 'adaptive-transcribe-unknown'
            unknown.mkdir(mode=0o700)
            (unknown / 'keep').write_text('unknown')
            external = Path(scratch) / 'external'
            external.mkdir(mode=0o700)
            (external / 'keep').write_text('external')
            (old / 'adaptive-transcribe-link').symlink_to(external, target_is_directory=True)
            current = root / current_id
            current.mkdir(mode=0o700)
            active = current / 'adaptive-transcribe-active'
            active.mkdir(mode=0o700)
            register_job(active)
            (active / 'input.wav').write_bytes(b'active')
            self.assertEqual(prepare_storage(root, current_id), current)
            self.assertFalse(stale.exists())
            self.assertEqual((unknown / 'keep').read_text(), 'unknown')
            self.assertEqual((external / 'keep').read_text(), 'external')
            self.assertEqual((active / 'input.wav').read_bytes(), b'active')
            self.assertEqual(prepare_storage(root, current_id), current)

    def test_cli_startup_recovers_previous_boot(self):
        with tempfile.TemporaryDirectory() as scratch:
            state = Path(scratch)
            if sys.platform == 'darwin':
                state = state / 'Library' / 'Application Support'
                state.mkdir(parents=True)
            root = state / 'adaptive-learning-os-transcription'
            old = prepare_storage(root, str(uuid.uuid4()))
            stale = old / 'adaptive-transcribe-stale'
            stale.mkdir(mode=0o700)
            register_job(stale)
            (stale / 'input.wav').write_bytes(b'synthetic')
            unknown = old / 'unknown'
            unknown.mkdir(mode=0o700)
            (unknown / 'keep').write_text('unknown')
            current = root / boot_id()
            current.mkdir(mode=0o700)
            active = current / 'adaptive-transcribe-active'
            active.mkdir(mode=0o700)
            register_job(active)
            (active / 'input.wav').write_bytes(b'current')
            env = dict(os.environ, HOME=scratch, XDG_STATE_HOME=scratch,
                       PYTHONIOENCODING='utf-8')
            script = Path(__file__).with_name('local_server.py').resolve()
            bootstrap = (
                'import faulthandler, runpy, sys; '
                'faulthandler.dump_traceback_later(10); '
                'sys.path.insert(0, sys.argv[1]); '
                'sys.argv = sys.argv[2:]; '
                'runpy.run_path(sys.argv[0], run_name="__main__")'
            )
            command = [sys._base_executable, '-u', '-c', bootstrap,
                       str(script.parent), str(script), '--port', '0']
            with subprocess.Popen(command, env=env, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT) as server:
                try:
                    deadline = time.monotonic() + 15
                    output = b''
                    match = None
                    while time.monotonic() < deadline:
                        ready, _, _ = select.select(
                            [server.stdout], [], [], max(0, deadline - time.monotonic()))
                        if not ready:
                            break
                        chunk = os.read(server.stdout.fileno(), 4096)
                        if not chunk:
                            break
                        output += chunk
                        match = re.search(rb'http://127\.0\.0\.1:(\d+)', output)
                        if match:
                            break
                    self.assertIsNotNone(
                        match, f'CLI exit status: {server.poll()}; output:\n'
                        + output.decode('utf-8', errors='replace'))
                    url = 'http://127.0.0.1:' + match.group(1).decode('ascii') + '/'
                    with urllib.request.urlopen(url, timeout=5) as response:
                        self.assertEqual(response.status, 200)
                    self.assertFalse(stale.exists())
                    self.assertEqual((unknown / 'keep').read_text(), 'unknown')
                    self.assertEqual((active / 'input.wav').read_bytes(), b'current')
                finally:
                    if server.poll() is None:
                        server.terminate()
                        try:
                            server.wait(timeout=5)
                        except subprocess.TimeoutExpired:
                            server.kill()
                            server.wait(timeout=5)

    @unittest.skipUnless(sys.platform.startswith('linux'), 'Linux XDG state path')
    def test_cli_state_directory_selection(self):
        from local_server import main

        with tempfile.TemporaryDirectory() as scratch:
            home = Path(scratch) / 'home'
            home.mkdir()
            absolute = Path(scratch) / 'custom' / 'nested' / 'state'
            cases = [('relative-state', home / '.local' / 'state'),
                     ('', home / '.local' / 'state'), (str(absolute), absolute)]
            for setting, expected in cases:
                with self.subTest(setting=setting):
                    with patch.dict(os.environ, {'HOME': str(home), 'XDG_STATE_HOME': setting}), \
                            patch('sys.argv', ['local_server.py', '--port', '0']), \
                            patch('local_server.LocalServer') as server, \
                            patch('boot_cleanup.sync_directory', wraps=__import__('boot_cleanup').sync_directory) as sync:
                        main()
                    root = expected / 'adaptive-learning-os-transcription'
                    self.assertEqual(server.call_args.kwargs['storage'], root / boot_id())
                    self.assertTrue((root / boot_id()).is_dir())
                    synced = [call.args[0] for call in sync.call_args_list]
                    self.assertIn(expected, synced)
                    if setting == str(absolute):
                        self.assertIn(absolute.parent, synced)
                        self.assertIn(absolute.parent.parent, synced)
                        self.assertIn(Path(scratch), synced)

    def test_concurrent_startup_serializes_recovery(self):
        import fcntl

        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch) / 'state'
            old = prepare_storage(root, str(uuid.uuid4()))
            job = old / 'adaptive-transcribe-stale'
            job.mkdir(mode=0o700)
            register_job(job)
            (job / 'input.wav').write_bytes(b'synthetic')
            current = str(uuid.uuid4())
            command = [sys.executable, '-c',
                       'from boot_cleanup import prepare_storage; from pathlib import Path; '
                       'import sys; print("ready", flush=True); '
                       'prepare_storage(Path(sys.argv[1]), sys.argv[2])', str(root), current]
            fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX)
                with subprocess.Popen(command, cwd=Path(__file__).resolve().parent,
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
                    try:
                        ready, _, _ = select.select([child.stdout], [], [], 5)
                        self.assertTrue(ready)
                        self.assertEqual(child.stdout.readline().strip(), b'ready')
                        with self.assertRaises(subprocess.TimeoutExpired):
                            child.wait(timeout=0.2)
                        self.assertTrue(job.exists())
                        fcntl.flock(fd, fcntl.LOCK_UN)
                        _, errors = child.communicate(timeout=10)
                        self.assertEqual(child.returncode, 0, errors.decode())
                        self.assertFalse(job.exists())
                    finally:
                        if child.poll() is None:
                            child.kill()
                            child.wait(timeout=5)
            finally:
                os.close(fd)

    def test_interrupted_recovery_keeps_marker_and_retries(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch) / 'state'
            old = prepare_storage(root, str(uuid.uuid4()))
            job = old / 'adaptive-transcribe-interrupted'
            job.mkdir(mode=0o700)
            register_job(job)
            material = job / 'material'
            material.mkdir()
            (material / 'input.wav').write_bytes(b'synthetic')
            current = str(uuid.uuid4())
            with patch('boot_cleanup.shutil.rmtree', side_effect=OSError('interrupted')):
                with self.assertRaises(OSError):
                    prepare_storage(root, current)
            self.assertTrue((job / '.adaptive-owned').is_file())
            self.assertTrue(material.is_dir())
            prepare_storage(root, current)
            self.assertFalse(job.exists())

    def test_unsafe_state_root_is_rejected(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch) / 'state'
            root.mkdir(mode=0o755)
            root.chmod(0o755)
            with self.assertRaises(OSError):
                prepare_storage(root, str(uuid.uuid4()))
            link = Path(scratch) / 'link'
            link.symlink_to(root, target_is_directory=True)
            with self.assertRaises(OSError):
                prepare_storage(link, str(uuid.uuid4()))

    def test_replacement_with_copied_marker_is_preserved(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch) / 'state'
            old = prepare_storage(root, str(uuid.uuid4()))
            target = old / 'adaptive-transcribe-original'
            target.mkdir(mode=0o700)
            register_job(target)
            original = old / 'original'
            target.rename(original)
            target.mkdir(mode=0o700)
            marker = target / '.adaptive-owned'
            marker.write_bytes((original / marker.name).read_bytes())
            marker.chmod(0o600)
            (target / 'keep').write_text('replacement')
            prepare_storage(root, str(uuid.uuid4()))
            self.assertEqual((target / 'keep').read_text(), 'replacement')
            self.assertTrue(original.is_dir())

    def test_transcription_directory_registers_before_yield_and_cleans(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch) / 'state'
            storage = prepare_storage(root, str(uuid.uuid4()))
            with transcription_directory(storage) as folder:
                job = Path(folder)
                self.assertEqual(job.parent, storage)
                self.assertTrue((job / '.adaptive-owned').is_file())
                (job / 'input.wav').write_bytes(b'synthetic')
            self.assertFalse(job.exists())

    def test_final_rmdir_failure_restores_marker_for_retry(self):
        # POSIX job storage uses owner-only directory permissions.

        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch) / 'state'
            old = prepare_storage(root, str(uuid.uuid4()))
            job = old / 'adaptive-transcribe-rmdir'
            job.mkdir(mode=0o700)
            register_job(job)
            (job / 'input.wav').write_bytes(b'synthetic')
            current = str(uuid.uuid4())
            original_rmdir = Path.rmdir

            def fail_job_rmdir(path):
                if path == job:
                    raise PermissionError('injected final rmdir failure')
                return original_rmdir(path)

            with patch.object(Path, 'rmdir', fail_job_rmdir):
                with self.assertRaises(PermissionError):
                    prepare_storage(root, current)
            self.assertEqual(list(job.iterdir()), [job / '.adaptive-owned'])
            prepare_storage(root, current)
            self.assertFalse(job.exists())

    def test_normal_cleanup_interruption_preserves_marker_for_watchdog(self):
        with tempfile.TemporaryDirectory() as scratch:
            storage = prepare_storage(Path(scratch) / 'state', str(uuid.uuid4()))
            with patch('boot_cleanup.shutil.rmtree', side_effect=OSError('interrupted')):
                with self.assertRaises(OSError):
                    with transcription_directory(storage) as folder:
                        job = Path(folder)
                        material = job / 'material'
                        material.mkdir()
                        (material / 'input.wav').write_bytes(b'synthetic')
            # The independent watchdog retries after the parent closes its pipe.
            self.assertFalse(job.exists())

    def test_registered_watchdog_cleans_material(self):
        with tempfile.TemporaryDirectory() as scratch:
            storage = prepare_storage(Path(scratch) / 'state', str(uuid.uuid4()))
            job = storage / 'adaptive-transcribe-watchdog'
            job.mkdir(mode=0o700)
            register_job(job)
            (job / 'input.wav').write_bytes(b'synthetic')
            watchdog = Path(__file__).resolve().with_name('temp_cleanup.py')
            with subprocess.Popen([sys._base_executable, '-I', str(watchdog), str(job), 'registered'],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:
                self.assertEqual(child.stdout.read(1), b'1')
                child.stdin.close()
                self.assertEqual(child.wait(timeout=10), 0)
            self.assertFalse(job.exists())

    def test_registration_failure_prevents_material_access(self):
        with tempfile.TemporaryDirectory() as scratch:
            storage = prepare_storage(Path(scratch) / 'state', str(uuid.uuid4()))
            with patch('boot_cleanup.register_job', side_effect=OSError('synthetic failure')):
                with self.assertRaises(OSError):
                    with transcription_directory(storage):
                        self.fail('material access after failed registration')
            self.assertEqual(list(storage.iterdir()), [])



@unittest.skipUnless(sys.platform == 'win32', 'Windows boot storage')
class WindowsBootCleanupTests(unittest.TestCase):

    def test_recovery_preserves_replaced_and_hardlinked_markers(self):
        from boot_cleanup import private_directory

        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch) / 'state'
            old = prepare_storage(root, str(uuid.uuid4()))
            replaced = old / 'adaptive-transcribe-replaced'
            private_directory(replaced, exist_ok=False)
            register_job(replaced)
            original = old / 'original'
            replaced.rename(original)
            private_directory(replaced, exist_ok=False)
            (replaced / '.adaptive-owned').write_bytes(
                (original / '.adaptive-owned').read_bytes())
            (replaced / 'keep').write_bytes(b'replacement')
            linked = old / 'adaptive-transcribe-hardlink'
            private_directory(linked, exist_ok=False)
            register_job(linked)
            os.link(linked / '.adaptive-owned', old / 'marker-copy')
            (linked / 'keep').write_bytes(b'hardlink')
            prepare_storage(root, str(uuid.uuid4()))
            self.assertEqual((replaced / 'keep').read_bytes(), b'replacement')
            self.assertEqual((linked / 'keep').read_bytes(), b'hardlink')
            self.assertTrue(original.is_dir())

    def test_recovery_does_not_follow_junctions(self):
        from boot_cleanup import private_directory

        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch) / 'state'
            old = prepare_storage(root, str(uuid.uuid4()))
            external = Path(scratch) / 'external'
            private_directory(external, exist_ok=False)
            (external / 'keep').write_bytes(b'external')
            stale = old / 'adaptive-transcribe-stale'
            private_directory(stale, exist_ok=False)
            register_job(stale)
            top_link = old / 'adaptive-transcribe-link'
            nested = stale / 'subdirectory'
            nested.mkdir()
            nested_link = nested / 'junction'
            direct_link = stale / 'junction'
            for link in (top_link, direct_link, nested_link):
                result = subprocess.run(
                    ['cmd.exe', '/d', '/c', 'mklink', '/J', str(link), str(external)],
                    capture_output=True, timeout=5)
                self.assertEqual(result.returncode, 0, result.stderr)
            try:
                prepare_storage(root, str(uuid.uuid4()))
                self.assertFalse(stale.exists())
                self.assertTrue(top_link.exists())
                self.assertEqual((external / 'keep').read_bytes(), b'external')
            finally:
                for link in (top_link, direct_link, nested_link):
                    if link.exists():
                        link.rmdir()


    def test_recovery_preserves_unknown_nested_reparse_point(self):
        import stat
        from types import SimpleNamespace
        from boot_cleanup import private_directory

        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch) / 'state'
            old = prepare_storage(root, str(uuid.uuid4()))
            job = old / 'adaptive-transcribe-unknown-reparse'
            private_directory(job, exist_ok=False)
            register_job(job)
            marker = job / '.adaptive-owned'
            ownership = marker.read_bytes()
            nested = job / 'nested'
            nested.mkdir()
            entry = nested / 'input.wav'
            entry.write_bytes(b'synthetic')
            current = str(uuid.uuid4())
            original_lstat = Path.lstat

            def lstat(path):
                if path == entry:
                    return SimpleNamespace(
                        st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT,
                        st_reparse_tag=0x80000042)
                return original_lstat(path)

            with patch.object(Path, 'lstat', lstat):
                with self.assertRaisesRegex(OSError, 'Unrecognized reparse point'):
                    prepare_storage(root, current)
            self.assertEqual(marker.read_bytes(), ownership)
            self.assertEqual(entry.read_bytes(), b'synthetic')
            prepare_storage(root, current)
            self.assertFalse(job.exists())

    def test_registered_cleanup_rejects_replaced_directory(self):
        from boot_cleanup import private_directory, remove_registered_job

        with tempfile.TemporaryDirectory() as scratch:
            storage = prepare_storage(Path(scratch) / 'state', str(uuid.uuid4()))
            job = storage / 'adaptive-transcribe-replaced'
            private_directory(job, exist_ok=False)
            register_job(job)
            identity = job.lstat()
            job.rename(storage / 'original')
            private_directory(job, exist_ok=False)
            register_job(job)
            (job / 'keep').write_bytes(b'replacement')
            with self.assertRaises(OSError):
                remove_registered_job(job, identity=identity)
            self.assertEqual((job / 'keep').read_bytes(), b'replacement')

    def test_registered_cleanup_rejects_unsafe_parent(self):
        from boot_cleanup import private_directory, remove_registered_job

        with tempfile.TemporaryDirectory() as scratch:
            storage = prepare_storage(Path(scratch) / 'state', str(uuid.uuid4()))
            job = storage / 'adaptive-transcribe-parent'
            private_directory(job, exist_ok=False)
            register_job(job)
            (job / 'keep').write_bytes(b'synthetic')
            from windows_storage import is_private_directory
            with patch('windows_storage.is_private_directory',
                       side_effect=lambda path: path != storage and is_private_directory(path)):
                with self.assertRaises(OSError):
                    remove_registered_job(job, identity=job.lstat())
            self.assertEqual((job / 'keep').read_bytes(), b'synthetic')

    def test_concurrent_recovery_waits_for_storage_lock(self):
        import queue
        import threading
        from boot_cleanup import private_directory
        from windows_storage import storage_lock

        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch) / 'state'
            old = prepare_storage(root, str(uuid.uuid4()))
            job = old / 'adaptive-transcribe-stale'
            private_directory(job, exist_ok=False)
            register_job(job)
            (job / 'input.wav').write_bytes(b'synthetic')
            command = [sys._base_executable, '-c',
                       'from boot_cleanup import prepare_storage; from pathlib import Path; '
                       'import sys; print("ready", flush=True); '
                       'prepare_storage(Path(sys.argv[1]), sys.argv[2])',
                       str(root), str(uuid.uuid4())]
            child = None
            try:
                with storage_lock(root):
                    child = subprocess.Popen(command, cwd=Path(__file__).resolve().parent,
                                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                    ready = queue.Queue()
                    reader = threading.Thread(target=lambda: ready.put(child.stdout.readline()),
                                              daemon=True)
                    reader.start()
                    self.assertEqual(ready.get(timeout=5).strip(), b'ready')
                    with self.assertRaises(subprocess.TimeoutExpired):
                        child.wait(timeout=0.2)
                    self.assertTrue(job.exists())
                _, errors = child.communicate(timeout=10)
                self.assertEqual(child.returncode, 0, errors.decode(errors='replace'))
                self.assertFalse(job.exists())
            finally:
                if child is not None:
                    if child.poll() is None:
                        child.kill()
                        child.wait(timeout=5)
                    child.stdout.close()
                    child.stderr.close()

    def test_interrupted_recovery_retains_marker_for_retry(self):
        from boot_cleanup import private_directory

        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch) / 'state'
            old = prepare_storage(root, str(uuid.uuid4()))
            job = old / 'adaptive-transcribe-interrupted'
            private_directory(job, exist_ok=False)
            register_job(job)
            material = job / 'material'
            material.mkdir()
            (material / 'input.wav').write_bytes(b'synthetic')
            current = str(uuid.uuid4())
            with patch('boot_cleanup.remove_windows_child', side_effect=OSError('interrupted')):
                with self.assertRaises(OSError):
                    prepare_storage(root, current)
            self.assertTrue((job / '.adaptive-owned').is_file())
            self.assertTrue(material.is_dir())
            prepare_storage(root, current)
            self.assertFalse(job.exists())

    def test_final_rmdir_failure_restores_marker_for_retry(self):
        from boot_cleanup import private_directory

        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch) / 'state'
            old = prepare_storage(root, str(uuid.uuid4()))
            job = old / 'adaptive-transcribe-rmdir'
            private_directory(job, exist_ok=False)
            register_job(job)
            (job / 'input.wav').write_bytes(b'synthetic')
            current = str(uuid.uuid4())
            original_rmdir = Path.rmdir

            def fail_job_rmdir(path):
                if path == job:
                    raise PermissionError('injected final rmdir failure')
                return original_rmdir(path)

            with patch.object(Path, 'rmdir', fail_job_rmdir):
                with self.assertRaises(PermissionError):
                    prepare_storage(root, current)
            self.assertEqual(list(job.iterdir()), [job / '.adaptive-owned'])
            prepare_storage(root, current)
            self.assertFalse(job.exists())

    def test_cli_startup_recovers_previous_boot(self):
        import queue
        import threading
        from boot_cleanup import private_directory

        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch) / 'adaptive-learning-os-transcription'
            old = prepare_storage(root, str(uuid.uuid4()))
            stale = old / 'adaptive-transcribe-stale'
            private_directory(stale, exist_ok=False)
            register_job(stale)
            (stale / 'input.wav').write_bytes(b'synthetic')
            unknown = old / 'unknown'
            private_directory(unknown, exist_ok=False)
            (unknown / 'keep').write_bytes(b'unknown')
            current = root / boot_id()
            private_directory(current)
            active = current / 'adaptive-transcribe-active'
            private_directory(active, exist_ok=False)
            register_job(active)
            (active / 'keep').write_bytes(b'active')
            env = dict(os.environ, LOCALAPPDATA=scratch, PYTHONIOENCODING='utf-8')
            script = Path(__file__).resolve().with_name('local_server.py')
            command = [sys._base_executable, '-u', str(script), '--port', '0']
            with subprocess.Popen(command, env=env, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT) as server:
                lines = queue.Queue()

                def read_output():
                    for line in iter(server.stdout.readline, b''):
                        lines.put(line)
                    lines.put(None)

                reader = threading.Thread(target=read_output, daemon=True)
                reader.start()
                try:
                    deadline = time.monotonic() + 15
                    output = b''
                    match = None
                    while time.monotonic() < deadline:
                        try:
                            line = lines.get(timeout=max(0, deadline - time.monotonic()))
                        except queue.Empty:
                            break
                        if line is None:
                            break
                        output += line
                        match = re.search(rb'http://127[.]0[.]0[.]1:(\d+)', output)
                        if match:
                            break
                    self.assertIsNotNone(match, output.decode('utf-8', errors='replace'))
                    url = 'http://127.0.0.1:' + match.group(1).decode('ascii') + '/'
                    with urllib.request.urlopen(url, timeout=5) as response:
                        self.assertEqual(response.status, 200)
                    self.assertFalse(stale.exists())
                    self.assertEqual((unknown / 'keep').read_bytes(), b'unknown')
                    self.assertEqual((active / 'keep').read_bytes(), b'active')
                finally:
                    if server.poll() is None:
                        server.terminate()
                        try:
                            server.wait(timeout=5)
                        except subprocess.TimeoutExpired:
                            server.kill()
                            server.wait(timeout=5)
                    reader.join(timeout=5)

    def test_previous_boot_cleanup_preserves_unknown_and_current_jobs(self):
        from boot_cleanup import private_directory

        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch) / 'state'
            old = prepare_storage(root, str(uuid.uuid4()))
            stale = old / 'adaptive-transcribe-stale'
            private_directory(stale, exist_ok=False)
            register_job(stale)
            (stale / 'input.wav').write_bytes(b'synthetic')
            unknown = old / 'adaptive-transcribe-unknown'
            private_directory(unknown, exist_ok=False)
            (unknown / 'keep').write_bytes(b'unknown')
            current_id = str(uuid.uuid4())
            current = prepare_storage(root, current_id)
            active = current / 'adaptive-transcribe-active'
            private_directory(active, exist_ok=False)
            register_job(active)
            (active / 'keep').write_bytes(b'active')
            self.assertEqual(prepare_storage(root, current_id), current)
            self.assertFalse(stale.exists())
            self.assertEqual((unknown / 'keep').read_bytes(), b'unknown')
            self.assertEqual((active / 'keep').read_bytes(), b'active')

    def test_transcription_directory_registers_and_cleans(self):
        with tempfile.TemporaryDirectory() as scratch:
            storage = prepare_storage(Path(scratch) / 'state', str(uuid.uuid4()))
            with transcription_directory(storage) as folder:
                job = Path(folder)
                self.assertEqual(job.parent, storage)
                self.assertTrue((job / '.adaptive-owned').is_file())
                (job / 'input.wav').write_bytes(b'synthetic')
            self.assertFalse(job.exists())

    def test_registered_watchdog_cleans_material(self):
        from boot_cleanup import private_directory

        with tempfile.TemporaryDirectory() as scratch:
            storage = prepare_storage(Path(scratch) / 'state', str(uuid.uuid4()))
            job = storage / 'adaptive-transcribe-watchdog'
            private_directory(job, exist_ok=False)
            register_job(job)
            (job / 'input.wav').write_bytes(b'synthetic')
            watchdog = Path(__file__).resolve().with_name('temp_cleanup.py')
            with subprocess.Popen(
                [sys._base_executable, '-I', str(watchdog), str(job), 'registered'],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE
            ) as child:
                try:
                    self.assertEqual(child.stdout.read(1), b'1')
                    child.stdin.close()
                    self.assertEqual(child.wait(timeout=10), 0)
                finally:
                    if child.poll() is None:
                        child.kill()
                        child.wait(timeout=5)
            self.assertFalse(job.exists())

    def test_registration_failure_prevents_material_access(self):
        with tempfile.TemporaryDirectory() as scratch:
            storage = prepare_storage(Path(scratch) / 'state', str(uuid.uuid4()))
            with patch('boot_cleanup.register_job', side_effect=OSError('synthetic failure')):
                with self.assertRaises(OSError):
                    with transcription_directory(storage):
                        self.fail('material access after failed registration')
            self.assertEqual(list(storage.iterdir()), [])


if __name__ == '__main__':
    unittest.main()
