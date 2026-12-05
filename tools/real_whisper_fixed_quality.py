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
    args = parser.parse_args(argv)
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
    model = WhisperModel(args.model, device=args.device, compute_type=args.compute_type,
                         cpu_threads=4, local_files_only=True)
    started = time.monotonic()
    segments = list(transcribe_segments(model, audio, 'zh', device=args.device))
    render_srt(segments)
    duration = len(audio) / SAMPLE_RATE
    if any(segment.end > duration + 0.001 for segment in segments):
        raise ValueError('Subtitle extends beyond audio duration')
    result = score(reference, ''.join(segment.text for segment in segments), converter)
    passed = result['cer'] <= args.cer_limit
    print(json.dumps({**result, 'passed': passed, 'cer_limit': args.cer_limit,
                      'audio_sha256': audio_hash, 'reference_sha256': reference_hash,
                      'duration_seconds': duration, 'cues': len(segments),
                      'inference_seconds': round(time.monotonic() - started, 2),
                      'platform': platform.platform(), 'machine': platform.machine(),
                      'model': args.model, 'device': args.device, 'compute_type': args.compute_type,
                      'faster_whisper': version('faster-whisper'), 'ctranslate2': version('ctranslate2'),
                      'av': version('av'), 'opencc': version('opencc-python-reimplemented')}))
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
