"""Real POSIX CLI owner-death acceptance with isolated storage and media."""
import argparse
import http.client
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
import uuid


def wait_for(check, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = check()
        if result:
            return result
        time.sleep(.05)
    raise TimeoutError('Acceptance observation timed out')


def descendants(parent):
    output = subprocess.check_output(['ps', '-axo', 'pid=,ppid=,stat=,lstart=,command='], text=True)
    rows = {}
    for line in output.splitlines():
        fields = line.split(None, 8)
        if len(fields) == 9:
            pid, ppid = map(int, fields[:2])
            rows[pid] = (ppid, fields[2], ' '.join(fields[3:8]), fields[8])
    found = {parent}
    while True:
        expanded = found | {pid for pid, row in rows.items() if row[0] in found}
        if expanded == found:
            break
        found = expanded
    return rows, {pid: rows[pid] for pid in found - {parent} if pid in rows}


def run(audio, model):
    if not (sys.platform.startswith('linux') or sys.platform == 'darwin'):
        raise RuntimeError('POSIX runner required')
    with tempfile.TemporaryDirectory(prefix='adaptive-cli-exit-') as directory:
        root = Path(directory)
        env = dict(os.environ, HOME=str(root), XDG_STATE_HOME=str(root / 'state'), PYTHONUNBUFFERED='1')
        state = root / ('Library/Application Support' if sys.platform == 'darwin' else 'state')
        storage = state / 'adaptive-learning-os-transcription'
        sentinel = root / 'unrelated'
        sentinel.write_text('preserve', encoding='utf-8')
        server = subprocess.Popen([sys.executable, '-u', str(Path(__file__).with_name('local_server.py')),
                                   '--port', '0', '--model', model], env=env,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8')
        ready = threading.Event()
        lines = []
        result = []
        upload = None
        def read_server():
            for line in server.stdout:
                lines.append(line)
                if re.search(r'http://127\.0\.0\.1:\d+', line):
                    ready.set()
        reader = threading.Thread(target=read_server, daemon=True)
        reader.start()
        try:
            if not ready.wait(30):
                raise RuntimeError('CLI failed to start: ' + ''.join(lines[-3:]))
            port = int(re.search(r'http://127\.0\.0\.1:(\d+)', ''.join(lines)).group(1))
            origin = f'http://127.0.0.1:{port}'
            headers = {'Origin': origin, 'Referer': origin + '/', 'Sec-Fetch-Site': 'same-origin'}
            def post():
                conn = http.client.HTTPConnection('127.0.0.1', port, timeout=60)
                try:
                    conn.request('GET', '/api/session', headers=headers)
                    response = conn.getresponse()
                    session = json.loads(response.read())
                    if response.status != 200:
                        raise RuntimeError(f'Session HTTP {response.status}')
                    request_headers = dict(headers, **{'X-Local-Token': session['token'], 'X-Job-ID': str(uuid.uuid4()),
                        'X-Media-Extension': '.wav', 'Content-Type': 'application/octet-stream',
                        'Content-Length': str(audio.stat().st_size)})
                    with audio.open('rb') as body:
                        conn.request('POST', '/api/transcribe', body=body, headers=request_headers)
                        response = conn.getresponse()
                        response.read()
                        result.append(response.status)
                except (ConnectionError, http.client.RemoteDisconnected) as exc:
                    result.append(type(exc).__name__)
                except Exception as exc:
                    result.append('unexpected:' + type(exc).__name__)
                finally:
                    conn.close()
            upload = threading.Thread(target=post, daemon=True)
            upload.start()
            def observe_job():
                for job in storage.glob('*/adaptive-transcribe-*'):
                    source = job / 'input.wav'
                    if source.is_file() and source.stat().st_size == audio.stat().st_size and (job / '.adaptive-owned').is_file():
                        _, children = descendants(server.pid)
                        if any('transcribe_local.py' in row[3] and str(source) in row[3]
                               and 'posix_worker.py' not in row[3] and not row[1].startswith('Z')
                               for row in children.values()):
                            return job, children
                return None
            job, children = wait_for(observe_job)
            if server.poll() is not None:
                raise RuntimeError('CLI exited before forced termination')
            started = time.monotonic()
            server.kill()
            if server.wait(timeout=10) != -signal.SIGKILL:
                raise RuntimeError('Unexpected CLI termination status')
            def cleaned():
                rows, _ = descendants(server.pid)
                live = [pid for pid, old in children.items() if pid in rows and rows[pid][2] == old[2] and not rows[pid][1].startswith('Z')]
                return not job.exists() and not live
            wait_for(cleaned)
            upload.join(timeout=10)
            if upload.is_alive() or len(result) != 1 or result[0] not in ('RemoteDisconnected', 'ConnectionResetError', 'BrokenPipeError'):
                raise RuntimeError(f'Unexpected upload outcome: {result}')
            if list(storage.glob('*/adaptive-transcribe-*')) or sentinel.read_text(encoding='utf-8') != 'preserve':
                raise RuntimeError('Storage cleanup or unrelated sentinel check failed')
            print(json.dumps({'platform': sys.platform, 'server_exit': server.returncode, 'observed_descendants': len(children),
                              'post': result[0], 'cleanup_seconds': round(time.monotonic() - started, 3),
                              'storage_empty': True, 'sentinel_preserved': True}))
        finally:
            if server.poll() is None:
                server.kill()
                server.wait(timeout=10)
            if upload is not None:
                upload.join(timeout=10)
            reader.join(timeout=10)
            server.stdout.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('audio', type=Path)
    parser.add_argument('--model', required=True)
    args = parser.parse_args()
    run(args.audio.resolve(strict=True), args.model)
