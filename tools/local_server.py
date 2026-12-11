"""Opt-in, loopback-only static site and cancellable Whisper transcription server."""

import argparse
import json
import os
import secrets
import signal
import socket
from socketserver import TCPServer
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from contextlib import contextmanager
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from transcribe_local import LIMIT_EXIT_CODE, MAX_SRT_BYTES, MAX_SRT_CHARS

ROOT = Path(__file__).resolve().parents[1]
MAX_BYTES = 100 * 1024 * 1024
MAX_UPLOAD_SECONDS = 300
EXTENSIONS = {'.mp3', '.wav', '.m4a', '.mp4', '.webm'}
SYSTEM_POPEN = subprocess.Popen


@contextmanager
def registered_transcription_directory(storage):
    from boot_cleanup import register_job, remove_registered_job

    if sys.platform == 'win32':
        from boot_cleanup import private_directory
        folder = str(Path(storage) / ('adaptive-transcribe-' + uuid.uuid4().hex))
        private_directory(Path(folder), exist_ok=False)
    else:
        folder = tempfile.mkdtemp(prefix='adaptive-transcribe-', dir=storage)
    identity = Path(folder).lstat()
    registered = False
    try:
        register_job(folder)
        registered = True
        yield folder
    finally:
        remove_registered_job(folder, identity=identity, registration_failed=not registered)


@contextmanager
def transcription_directory(storage=None):
    """Give the upload a separate cleanup owner before accepting material bytes."""
    watcher = None
    try:
        options = {'dir': storage} if storage is not None else {}
        with (tempfile.TemporaryDirectory(prefix='adaptive-transcribe-', **options)
              if storage is None else registered_transcription_directory(storage)) as folder:
            if os.name in ('nt', 'posix'):
                watcher = SYSTEM_POPEN(
                    [sys._base_executable, '-I', str(ROOT / 'tools' / 'temp_cleanup.py'), folder]
                    + (['registered'] if storage is not None else []),
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    close_fds=True,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0,
                    start_new_session=os.name == 'posix',
                )
                # Wait for the cleanup process to capture the directory identity.
                ready = threading.Event()
                response = []

                def read_ready():
                    try:
                        response.append(watcher.stdout.read(1))
                    finally:
                        ready.set()

                reader = threading.Thread(target=read_ready, daemon=True)
                reader.start()
                if not ready.wait(5) or response != [b'1']:
                    raise OSError('Temporary directory cleanup process did not initialize')
                reader.join()
            yield folder
    finally:
        if watcher is not None:
            watcher.stdin.close()
            try:
                if watcher.wait(timeout=35) != 0:
                    raise OSError('Temporary directory cleanup not confirmed')
            except subprocess.TimeoutExpired as exc:
                raise OSError('Temporary directory cleanup not confirmed') from exc
            finally:
                watcher.stdout.close()


def close_worker_job(process):
    if process is None:
        return
    supervisor = getattr(process, '_transcription_supervisor', None)
    if supervisor is not None:
        supervisor.close()
        process._transcription_supervisor = None
    cgroup = getattr(process, '_transcription_cgroup', None)
    if cgroup is not None:
        cgroup.close()
        process._transcription_cgroup = None
        if cgroup.cpu_limit_exceeded:
            process._transcription_cpu_limit_exceeded = True
    handle = getattr(process, '_transcription_job', None)
    if handle is not None:
        from windows_job import close_job
        close_job(handle)
        process._transcription_job = None
    group = getattr(process, '_transcription_group', None)
    if group is not None:
        try:
            os.killpg(group, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process._transcription_group = None


def launch_worker(command):
    if sys.platform.startswith('linux'):
        from posix_cgroup import PosixCgroupJob
        cgroup = PosixCgroupJob.create()
        try:
            process = cgroup.launch(command)
        except BaseException:
            cgroup.close()
            raise
        process._transcription_cgroup = cgroup
        return process

    if os.name == 'posix':
        from posix_worker import PosixWorker
        process = PosixWorker(command, contained=sys.platform == 'darwin')
        process._transcription_supervisor = process
        return process

    flags = (subprocess.CREATE_NEW_PROCESS_GROUP | 0x00000004) if os.name == 'nt' else 0  # CREATE_SUSPENDED
    # POSIX descendants must not keep the server waiting on an inherited pipe.
    stderr = subprocess.DEVNULL if os.name == 'posix' else subprocess.PIPE
    process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=stderr,
                               creationflags=flags, start_new_session=os.name == 'posix')
    if os.name == 'nt' and hasattr(process, '_handle'):
        try:
            from windows_job import attach_job, resume_process
            process._transcription_job = attach_job(process)
            resume_process(process)
        except BaseException:
            close_worker_job(process)
            process.kill()
            process.wait(timeout=10)
            raise
    elif os.name == 'posix' and isinstance(process, SYSTEM_POPEN):
        # Only claim a group created for this worker, never the server group.
        try:
            if os.getpgid(process.pid) == process.pid:
                process._transcription_group = process.pid
        except ProcessLookupError:
            pass
    return process


def stop_process_tree(process):
    """Stop the active transcription process and its owned process group."""
    if process is None:
        return
    if (getattr(process, '_transcription_job', None) is not None
            or getattr(process, '_transcription_cgroup', None) is not None
            or getattr(process, '_transcription_supervisor', None) is not None
            or getattr(process, '_transcription_group', None) is not None):
        close_worker_job(process)
        return
    if process.poll() is not None:
        return
    if os.name == 'nt' and getattr(process, 'pid', None):
        killer = SYSTEM_POPEN(['taskkill', '/PID', str(process.pid), '/T', '/F'],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        killer.communicate(timeout=10)
    if process.poll() is None:
        process.terminate()


def valid_media(ext, header):
    if ext == '.mp3':
        return header.startswith(b'ID3') or (len(header) >= 2 and header[0] == 255 and header[1] & 224 == 224)
    if ext == '.wav':
        return header.startswith(b'RIFF') and header[8:12] == b'WAVE'
    if ext in {'.m4a', '.mp4'}:
        return header[4:8] == b'ftyp'
    return header.startswith(b'\x1a\x45\xdf\xa3') if ext == '.webm' else False


class LocalServer(ThreadingHTTPServer):
    daemon_threads = True

    def server_bind(self):
        # This local service uses its numeric bound address and needs no reverse DNS.
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def __init__(self, address, handler, model='small', *, batched=False, storage=None, legacy_export=False, semantic_embedder=None):
        super().__init__(address, handler)
        self.token = secrets.token_urlsafe(32)
        self.model = model
        self.batched = batched
        self.storage = storage
        self.legacy_export = legacy_export
        self.semantic_embedder = semantic_embedder
        self.semantic_lock = threading.Lock()
        self.tutor_lock = threading.Lock()
        self.lock = threading.Lock()
        self.active = None
        self.closing = False
        self.recovery_required = False
        self.recovery_process = None
        self.early_cancellations = {}

    def server_close(self):
        # Stop the child before closing the server; request threads own temp cleanup.
        with self.lock:
            self.closing = True
            job = self.active
            # An active handler owns communicate(); never drain its pipes concurrently.
            if self.recovery_process is not None and (
                    job is None or job['process'] is not self.recovery_process):
                try:
                    stop_process_tree(self.recovery_process)
                    self.recovery_process.communicate(timeout=10)
                except (OSError, subprocess.TimeoutExpired):
                    print('轉錄程序回收未確認，請檢查殘留程序及暫存資料。', file=sys.stderr)
                else:
                    self.recovery_process = None
            if job is not None:
                job['cancel'].set()
                process = job['process']
                if process is not None:
                    try:
                        stop_process_tree(process)
                    except (OSError, subprocess.TimeoutExpired):
                        self.recovery_required = True
                        self.recovery_process = process
                        print('轉錄程序終止未確認，請檢查殘留程序及暫存資料。', file=sys.stderr)
        super().server_close()
        # The handler owns its pipes and temporary directory. Wait outside the lock.
        if job is not None and job.get('finished') is not None:
            if not job['finished'].wait(timeout=16):
                print('轉錄請求清理未確認，請檢查殘留程序及暫存資料。', file=sys.stderr)


class Handler(SimpleHTTPRequestHandler):
    def setup(self):
        super().setup()
        # A client that stops sending an advertised body must not own the only slot forever.
        self.connection.settimeout(15)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def log_message(self, format, *args):
        # Avoid logging URLs, filenames or material contents.
        pass

    def _authorized(self):
        host = self.headers.get('Host', '')
        origin = self.headers.get('Origin', '')
        expected = f'http://127.0.0.1:{self.server.server_port}'
        referer = self.headers.get('Referer', '')
        same_site = origin == expected or (not origin and referer.startswith(expected + '/'))
        return (host == f'127.0.0.1:{self.server.server_port}' and same_site
                and secrets.compare_digest(self.headers.get('X-Local-Token', ''), self.server.token))

    def _json(self, status, value):
        payload = json.dumps(value, ensure_ascii=False).encode('utf-8')
        try:
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Length', str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        except (ConnectionError, OSError):
            pass

    def do_GET(self):
        self._serve_read_request()

    def do_HEAD(self):
        self._serve_read_request()

    def _serve_read_request(self):
        path = urlsplit(self.path).path
        host = self.headers.get('Host')
        legacy = self.server.legacy_export and host == f'localhost:{self.server.server_port}'
        if host != f'127.0.0.1:{self.server.server_port}' and not legacy:
            return self.send_error(403)
        if path == '/api/session':
            if legacy:
                return self.send_error(403)
            if self.command != 'GET':
                return self.send_error(405)
            expected = f'http://127.0.0.1:{self.server.server_port}'
            if (self.headers.get('Referer', '').split('?', 1)[0].split('#', 1)[0].startswith(expected + '/') is False
                    or self.headers.get('Sec-Fetch-Site', 'same-origin') != 'same-origin'):
                return self._json(403, {'error': '僅限本站取得工作階段'})
            return self._json(200, {'token': self.server.token})
        # Do not serve repo internals, .git, documents, or local attachments.
        if path not in {'/', '/index.html', '/styles.css'} and not path.startswith(('/src/', '/vendor/')):
            return self.send_error(404)
        decoded = unquote(path)
        if decoded != path or '\\' in decoded or any(part in {'.', '..'} for part in decoded.split('/')):
            return self.send_error(404)
        candidate = (ROOT / path.lstrip('/')).resolve()
        if not candidate.is_file() and path != '/':
            return self.send_error(404)
        if path != '/' and (ROOT not in candidate.parents or any(part.startswith('.') for part in candidate.relative_to(ROOT).parts)):
            return self.send_error(404)
        if path.startswith(('/src/', '/vendor/')) and (candidate.relative_to(ROOT).parts[0] != path.split('/')[1]
                or candidate.suffix.lower() not in {'.js', '.mjs', '.wasm', '.gz', '.json'}):
            return self.send_error(404)
        if self.command == 'HEAD':
            return super().do_HEAD()
        return super().do_GET()

    def finish(self):
        # Deliver the final response before closing a socket with unread upload data.
        # Bound the drain independently of the advertised Content-Length.
        try:
            super().finish()
        finally:
            if getattr(self, 'command', None) == 'POST':
                try:
                    self.connection.shutdown(socket.SHUT_WR)
                    self.connection.settimeout(.05)
                    deadline = time.monotonic() + .2
                    remaining = 65536
                    while remaining and time.monotonic() < deadline:
                        data = self.connection.recv(min(remaining, 8192))
                        if not data:
                            break
                        remaining -= len(data)
                except OSError:
                    pass

    def _semantic_search(self):
        from semantic_search import search, MAX_QUERY, MAX_MATERIAL
        if not self._authorized():
            return self._json(403, {'error': 'Unauthorized'})
        if self.server.semantic_embedder is None:
            return self._json(503, {'error': 'Local semantic model unavailable'})
        if self.headers.get_content_type() != 'application/json':
            return self._json(415, {'error': 'JSON required'})
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 1250000:
                return self._json(413, {'error': 'Invalid body size'})
            deadline = time.monotonic() + 15
            payload = bytearray()
            while len(payload) < size:
                remaining_time = deadline - time.monotonic()
                if remaining_time <= 0:
                    raise TimeoutError
                self.connection.settimeout(remaining_time)
                chunk = self.rfile.read1(min(65536, size - len(payload)))
                if not chunk:
                    raise ValueError
                payload.extend(chunk)
            self.connection.settimeout(15)
            body = json.loads(payload.decode('utf-8'))
            query, material = body['query'], body['material']
            if not isinstance(query, str) or not query.strip() or len(query) > MAX_QUERY:
                raise ValueError
            if not isinstance(material, str) or len(material) > MAX_MATERIAL:
                raise ValueError
        except (ValueError, TypeError, KeyError, OSError):
            return self._json(400, {'error': 'Invalid search input'})
        if not self.server.semantic_lock.acquire(blocking=False):
            return self._json(409, {'error': 'Search already running'})
        try:
            results = search(query, material, self.server.semantic_embedder)
        except Exception:
            return self._json(503, {'error': 'Local semantic inference failed'})
        finally:
            self.server.semantic_lock.release()
        return self._json(200, {'results': results})

    def _tutor(self):
        from tutor_provider import configured_providers, request_tutor, TutorError, MAX_PROMPT
        if not self._authorized():
            return self._json(403, {'error': 'Unauthorized'})
        if self.headers.get_content_type() != 'application/json':
            return self._json(415, {'error': 'JSON required'})
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 150000:
                return self._json(413, {'error': 'Invalid body size'})
            deadline = time.monotonic() + 15
            payload = bytearray()
            while len(payload) < size:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError
                self.connection.settimeout(remaining)
                chunk = self.rfile.read1(min(65536, size - len(payload)))
                if not chunk:
                    raise ValueError
                payload.extend(chunk)
            self.connection.settimeout(15)
            body = json.loads(payload.decode('utf-8'))
            if not isinstance(body, dict):
                raise ValueError
            if body == {'action': 'providers'}:
                return self._json(200, {'providers': configured_providers()})
            if set(body) != {'provider', 'prompt', 'consent'} or body['consent'] is not True:
                raise ValueError
            provider, prompt = body['provider'], body['prompt']
            if not isinstance(provider, str) or not isinstance(prompt, str) or not prompt.strip() or len(prompt) > MAX_PROMPT:
                raise ValueError
        except (ValueError, TypeError, OSError):
            return self._json(400, {'error': 'Invalid tutor request or missing consent'})
        if provider not in configured_providers():
            return self._json(503, {'error': 'Tutor provider unavailable'})
        if not self.server.tutor_lock.acquire(blocking=False):
            return self._json(409, {'error': 'Tutor request already running'})
        try:
            answer = request_tutor(provider, prompt)
        except TutorError:
            return self._json(502, {'error': 'Tutor provider request failed'})
        finally:
            self.server.tutor_lock.release()
        return self._json(200, {'answer': answer})



    def do_POST(self):
        if urlsplit(self.path).path == '/api/tutor':
            return self._tutor()
        if urlsplit(self.path).path == '/api/semantic-search':
            return self._semantic_search()
        if urlsplit(self.path).path != '/api/transcribe' or not self._authorized():
            return self._json(403, {'error': '來源或授權不符'})
        job_id = self.headers.get('X-Job-ID', '')
        try:
            uuid.UUID(job_id)
            size = int(self.headers.get('Content-Length', '0'))
        except (ValueError, TypeError):
            return self._json(400, {'error': '任務或大小無效'})
        ext = self.headers.get('X-Media-Extension', '').lower()
        if ext not in EXTENSIONS or not 0 < size <= MAX_BYTES:
            return self._json(413, {'error': '影音格式或大小無效'})
        with self.server.lock:
            now = time.monotonic()
            self.server.early_cancellations = {key: expiry for key, expiry in self.server.early_cancellations.items() if expiry > now}
            if self.server.closing:
                return self._json(503, {'error': '本機服務正在關閉'})
            if self.server.recovery_required:
                return self._json(503, {'error': '轉錄程序終止狀態未確認，請重新啟動本機服務'})
            if self.server.active is not None:
                return self._json(409, {'error': '已有轉錄進行中'})
            job = {'id': job_id, 'cancel': threading.Event(), 'process': None,
                   'finished': threading.Event()}
            if self.server.early_cancellations.pop(job_id, 0) > now:
                job['cancel'].set()
            self.server.active = job
        try:
            with transcription_directory(self.server.storage) as folder:
                # Select a server-owned literal filename; never concatenate request data.
                if ext == '.mp3':
                    source = Path(folder) / 'input.mp3'
                elif ext == '.wav':
                    source = Path(folder) / 'input.wav'
                elif ext == '.m4a':
                    source = Path(folder) / 'input.m4a'
                elif ext == '.mp4':
                    source = Path(folder) / 'input.mp4'
                else:
                    source = Path(folder) / 'input.webm'
                with source.open('xb') as stream:
                    remaining = size
                    upload_deadline = time.monotonic() + MAX_UPLOAD_SECONDS
                    deadline = time.monotonic() + 15
                    while remaining:
                        if job['cancel'].is_set():
                            return self._json(409, {'error': '轉錄已取消'})
                        if time.monotonic() >= min(deadline, upload_deadline):
                            raise TimeoutError
                        # Nonblocking read1 also consumes bytes buffered during header parsing.
                        # Restore blocking mode before sending any response.
                        self.connection.setblocking(False)
                        try:
                            try:
                                chunk = self.rfile.read1(min(65536, remaining))
                            except BlockingIOError:
                                chunk = None
                            if not chunk:
                                # read1 returns empty for both EOF and would-block. A raw
                                # peek distinguishes them once buffered data is exhausted.
                                try:
                                    pending = self.connection.recv(1, socket.MSG_PEEK)
                                except BlockingIOError:
                                    pending = None
                        finally:
                            self.connection.settimeout(15)
                        if job['cancel'].is_set():
                            return self._json(409, {'error': '轉錄已取消'})
                        if time.monotonic() >= min(deadline, upload_deadline):
                            raise TimeoutError
                        if not chunk:
                            if pending == b'':
                                return self._json(400, {'error': '影音內容不完整'})
                            job['cancel'].wait(.05)
                            continue
                        deadline = time.monotonic() + 15
                        if job['cancel'].is_set():
                            return self._json(409, {'error': '轉錄已取消'})
                        stream.write(chunk)
                        remaining -= len(chunk)
                with source.open('rb') as stream:
                    header = stream.read(16)
                if not valid_media(ext, header):
                    return self._json(415, {'error': '影音檔頭不符'})
                if job['cancel'].is_set():
                    return self._json(409, {'error': '轉錄已取消'})
                target = Path(folder) / 'output.srt'
                command = [sys.executable, str(ROOT / 'tools' / 'transcribe_local.py'), str(source), '--output', str(target), '--model', self.server.model]
                if self.server.batched:
                    command.append('--batched')
                with self.server.lock:
                    if job['cancel'].is_set():
                        return self._json(409, {'error': '轉錄已取消'})
                    process = launch_worker(command)
                    job['process'] = process
                try:
                    _, errors = process.communicate(timeout=1800)
                except subprocess.TimeoutExpired:
                    try:
                        with self.server.lock:
                            stop_process_tree(process)
                        process.communicate(timeout=10)
                    except (OSError, subprocess.TimeoutExpired):
                        with self.server.lock:
                            self.server.recovery_required = True
                            self.server.recovery_process = process
                        return self._json(504, {'error': '轉錄逾時，未能確認程序已終止，請重新啟動本機服務'})
                    return self._json(504, {'error': '轉錄逾時，已終止'})
                with self.server.lock:
                    close_worker_job(process)
                if getattr(process, '_transcription_cpu_limit_exceeded', False):
                    return self._json(504, {'error': '轉錄 CPU 使用時間超過限制'})
                if job['cancel'].is_set():
                    return self._json(409, {'error': '轉錄已取消'})
                if process.returncode == LIMIT_EXIT_CODE:
                    return self._json(413, {'error': '音訊或逐字稿過長，請分段轉錄'})
                if process.returncode != 0:
                    return self._json(500, {'error': '本機轉錄失敗，請檢查 Whisper 安裝及模型相容性'})
                if target.stat().st_size > MAX_SRT_BYTES:
                    return self._json(413, {'error': '逐字稿過長，請分段轉錄'})
                content = target.read_text(encoding='utf-8')
                if len(content) > MAX_SRT_CHARS:
                    return self._json(413, {'error': '逐字稿過長，請分段轉錄'})
                return self._json(200, {'srt': content})
        except TimeoutError:
            return self._json(408, {'error': '影音上傳逾時'})
        except (OSError, ValueError):
            return self._json(500, {'error': '本機轉錄處理失敗'})
        finally:
            with self.server.lock:
                try:
                    close_worker_job(job['process'])
                except OSError:
                    self.server.recovery_required = True
                    self.server.recovery_process = job['process']
                if self.server.active is job:
                    self.server.active = None
                job['finished'].set()

    def do_DELETE(self):
        if urlsplit(self.path).path != '/api/transcribe' or not self._authorized():
            return self._json(403, {'error': '來源或授權不符'})
        job_id = self.headers.get('X-Job-ID', '')
        try:
            uuid.UUID(job_id)
        except ValueError:
            return self._json(400, {'error': '任務識別無效'})
        with self.server.lock:
            job = self.server.active
            if job and job['id'] == job_id:
                job['cancel'].set()
                if job['process']:
                    try:
                        stop_process_tree(job['process'])
                    except (OSError, subprocess.TimeoutExpired):
                        self.server.recovery_required = True
                        self.server.recovery_process = job['process']
                        return self._json(503, {'error': '未能確認轉錄程序已終止，請重新啟動本機服務'})
            else:
                now = time.monotonic()
                self.server.early_cancellations = {key: expiry for key, expiry in self.server.early_cancellations.items() if expiry > now}
                if len(self.server.early_cancellations) >= 64:
                    return self._json(429, {'error': '取消請求過多'})
                self.server.early_cancellations[job_id] = now + 60
        return self._json(200, {'cancelled': True})


def main():
    parser = argparse.ArgumentParser(description='本機限定的一鍵 Whisper 自修網站，僅綁定 127.0.0.1')
    parser.add_argument('--port', type=int, default=4173)
    parser.add_argument('--model', default='small')
    parser.add_argument('--batched', action='store_true', help='啟用 CPU 批次轉錄')
    parser.add_argument('--legacy-export', action='store_true', help='Temporarily allow localhost static resources for legacy backup export')
    parser.add_argument('--semantic-model-dir', type=Path)
    options = parser.parse_args()
    semantic_embedder = None
    if options.semantic_model_dir is not None:
        from semantic_search import LocalEmbedder
        try:
            semantic_embedder = LocalEmbedder(options.semantic_model_dir)
        except Exception:
            print('Local semantic model could not be loaded; semantic search disabled.', file=sys.stderr)
    storage = None
    if sys.platform == 'win32':
        from boot_cleanup import boot_id, prepare_storage
        state = Path(os.environ.get('LOCALAPPDATA', ''))
        if not state.is_absolute() or not state.is_dir():
            raise OSError('LOCALAPPDATA must be an existing absolute directory')
        storage = prepare_storage(state / 'adaptive-learning-os-transcription', boot_id())
    elif sys.platform.startswith('linux') or sys.platform == 'darwin':
        from boot_cleanup import boot_id, prepare_storage
        if sys.platform == 'darwin':
            state = Path.home() / 'Library' / 'Application Support'
        else:
            state = Path(os.environ.get('XDG_STATE_HOME', ''))
            if not state.is_absolute():
                state = Path.home() / '.local' / 'state'
        missing = []
        parent = state
        while not parent.exists():
            missing.append(parent)
            parent = parent.parent
        state.mkdir(parents=True, exist_ok=True)
        from boot_cleanup import sync_directory
        for directory in reversed(missing):
            sync_directory(directory.parent)
        storage = prepare_storage(state / 'adaptive-learning-os-transcription', boot_id())
    with LocalServer(('127.0.0.1', options.port), Handler, options.model,
                     batched=options.batched, storage=storage, legacy_export=options.legacy_export,
                     semantic_embedder=semantic_embedder) as server:
        print(f'本機自修網站：http://127.0.0.1:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
