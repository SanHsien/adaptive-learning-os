"""Measure fixed, authorized zh-TW audio against a human reference."""
import argparse
import hashlib
import json
import platform
import time
import unicodedata
from pathlib import Path

from real_whisper_quality_matrix import edit_distance
from transcribe_local import MAX_BYTES, SUPPORTED, SAMPLE_RATE, decode_bounded, render_srt, transcribe_segments


def sha256(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def normalize(text, converter):
    text = converter.convert(unicodedata.normalize('NFKC', text)).casefold()
    return ''.join(char for char in text if char.isalnum())


def score(reference, hypothesis, converter):
    expected = normalize(reference, converter)
    if not expected:
        raise ValueError('Empty normalized reference')
    actual = normalize(hypothesis, converter)
    errors = edit_distance(expected, actual)
    return {'errors': errors, 'reference_chars': len(expected),
            'cer': errors / len(expected)}


def parse_srt(content, duration):
    import re
    def seconds(value):
        h, m, s, ms = map(int, re.split('[:,]', value))
        if m >= 60 or s >= 60:
            raise ValueError('Invalid SRT timestamp')
        return h * 3600 + m * 60 + s + ms / 1000

    blocks = re.split(r'\n\s*\n', content.replace('\r\n', '\n').strip())
    texts = []
    previous = 0
    for index, block in enumerate(blocks, 1):
        lines = block.splitlines()
        if len(lines) < 3 or lines[0] != str(index):
            raise ValueError('Invalid SRT cue')
        match = re.fullmatch(r'(\d{2,}:\d{2}:\d{2},\d{3}) --> (\d{2,}:\d{2}:\d{2},\d{3})', lines[1])
        if not match:
            raise ValueError('Invalid SRT timing')
        start, end = map(seconds, match.groups())
        if not previous <= start < end <= duration + 0.001:
            raise ValueError('Invalid SRT timeline')
        texts.append(' '.join(lines[2:]))
        previous = end
    return ''.join(texts), len(texts)


def http_transcribe(audio, model):
    import http.client
    import tempfile
    import threading
    import uuid
    from boot_cleanup import boot_id, prepare_storage
    from local_server import Handler, LocalServer

    with tempfile.TemporaryDirectory(prefix='adaptive-fixed-quality-') as directory:
        storage = prepare_storage(Path(directory) / 'storage', boot_id())
        server = LocalServer(('127.0.0.1', 0), Handler, model, storage=storage)
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        origin = f'http://127.0.0.1:{server.server_port}'
        connection = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=1900)
        headers = {'Origin': origin, 'Referer': origin + '/', 'Sec-Fetch-Site': 'same-origin'}
        try:
            connection.request('GET', '/api/session', headers=headers)
            response = connection.getresponse()
            session = json.loads(response.read())
            if response.status != 200:
                raise RuntimeError(f'Session HTTP {response.status}')
            headers.update({'X-Local-Token': session['token'], 'X-Job-ID': str(uuid.uuid4()),
                            'X-Media-Extension': audio.suffix.lower(),
                            'Content-Type': 'application/octet-stream',
                            'Content-Length': str(audio.stat().st_size)})
            with audio.open('rb') as body:
                connection.request('POST', '/api/transcribe', body=body, headers=headers)
                response = connection.getresponse()
                result = json.loads(response.read())
            if response.status != 200:
                raise RuntimeError(f'Transcription HTTP {response.status}')
        finally:
            connection.close()
            server.shutdown()
            thread.join()
            server.server_close()
        if server.active is not None or server.recovery_required or any(storage.iterdir()):
            raise RuntimeError('HTTP transcription cleanup incomplete')
        return result['srt']

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('audio', type=Path)
    parser.add_argument('reference', type=Path, help='UTF-8 human reference transcript')
    parser.add_argument('--audio-sha256', required=True)
    parser.add_argument('--reference-sha256', required=True)
    parser.add_argument('--cer-limit', required=True, type=float)
    parser.add_argument('--model', default='small')
    parser.add_argument('--device', choices=('cpu', 'cuda'), default='cpu')
    parser.add_argument('--compute-type', default='int8')
    parser.add_argument('--http', action='store_true', help='Use the production local HTTP launcher')
    args = parser.parse_args(argv)
    if args.http and (args.device != 'cpu' or args.compute_type != 'int8'):
        parser.error('HTTP uses production device and compute selection')
    if not 0 <= args.cer_limit <= 1:
        parser.error('CER limit must be between zero and one')
    if args.audio.suffix.lower() not in SUPPORTED or not 0 < args.audio.stat().st_size <= MAX_BYTES:
        parser.error('Unsupported or oversized audio')
    audio_hash, reference_hash = sha256(args.audio), sha256(args.reference)
    if (audio_hash, reference_hash) != (args.audio_sha256.lower(), args.reference_sha256.lower()):
        parser.error('Fixture SHA-256 mismatch')
    from opencc import OpenCC
    from faster_whisper import WhisperModel
    from importlib.metadata import version

    converter = OpenCC('s2twp')
    reference = args.reference.read_text(encoding='utf-8-sig')
    score(reference, '', converter)
    audio = decode_bounded(args.audio)
    duration = len(audio) / SAMPLE_RATE
    if args.http:
        del audio
        started = time.monotonic()
        hypothesis, cues = parse_srt(http_transcribe(args.audio, args.model), duration)
    else:
        model = WhisperModel(args.model, device=args.device, compute_type=args.compute_type,
                             cpu_threads=4, local_files_only=True)
        started = time.monotonic()
        segments = list(transcribe_segments(model, audio, 'zh', device=args.device))
        render_srt(segments)
        if any(segment.end > duration + 0.001 for segment in segments):
            raise ValueError('Subtitle extends beyond audio duration')
        hypothesis = ''.join(segment.text for segment in segments)
        cues = len(segments)
    result = score(reference, hypothesis, converter)
    passed = result['cer'] <= args.cer_limit
    print(json.dumps({**result, 'passed': passed, 'cer_limit': args.cer_limit,
                      'audio_sha256': audio_hash, 'reference_sha256': reference_hash,
                      'duration_seconds': duration, 'cues': cues,
                      'inference_seconds': round(time.monotonic() - started, 2),
                      'platform': platform.platform(), 'machine': platform.machine(),
                      'model': args.model, 'device': 'auto' if args.http else args.device, 'compute_type': 'auto' if args.http else args.compute_type,
                      'entrypoint': 'http' if args.http else 'direct',
                      'faster_whisper': version('faster-whisper'), 'ctranslate2': version('ctranslate2'),
                      'av': version('av'), 'opencc': version('opencc-python-reimplemented')}))
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
