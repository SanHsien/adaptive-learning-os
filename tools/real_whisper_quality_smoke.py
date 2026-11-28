"""Compare real CPU Whisper modes on synthetic educational speech."""
import json
import re
import subprocess
import tempfile
import time
import unicodedata
from pathlib import Path

from transcribe_local import SAMPLE_RATE, decode_bounded, render_srt, transcribe_segments

PHRASES = ('二加三等於五。七減四等於三。', '植物利用陽光進行光合作用。',
           '地球繞著太陽公轉。', '請先閱讀題目，再寫下你的答案。')


def normalize(text, *, preserve_boundaries=False):
    text = unicodedata.normalize('NFKC', text).translate(str.maketrans({
        '二': '2', '三': '3', '四': '4', '五': '5', '七': '7',
        '加': '+', '減': '-', '减': '-', '於': '于', '陽': '阳',
        '進': '进', '繞': '绕', '著': '着', '轉': '转',
        '請': '请', '閱': '阅', '讀': '读', '題': '题', '寫': '写',
    })).replace('等于', '=')
    if preserve_boundaries:
        return re.sub(r'\s*([+=-])\s*', r'\1', text)
    return ''.join(c for c in text if c.isalnum() or c in '+-=')


def equations_correct(text, equations):
    normalized = normalize(text, preserve_boundaries=True)
    matches = re.findall(r'(?<![\d+\-=])\d+[+\-]\d+=\d+(?![\d+\-=]|\.\d)', normalized)
    return matches == list(equations)


def measure(segments, intervals):
    transcript = normalize(''.join(s.text for s in segments))
    expected = normalize(''.join(PHRASES))
    coverage = [normalize(phrase) in transcript for phrase in PHRASES]
    aligned = []
    for phrase, (start, end) in zip(PHRASES, intervals):
        nearby = ''.join(s.text for s in segments
                         if s.start >= max(0, start - 1.0) and s.end <= end + 1.0)
        aligned.append(normalize(phrase) in normalize(nearby))
    return {
        'exact_normalized_match': transcript == expected,
        'arithmetic_correct': equations_correct(' '.join(s.text for s in segments), ('2+3=5', '7-4=3')),
        'phrase_coverage': sum(coverage),
        'aligned_phrases': sum(aligned),
        'total_phrases': len(PHRASES),
    }


def main():
    import numpy as np
    from faster_whisper import BatchedInferencePipeline, WhisperModel

    with tempfile.TemporaryDirectory(prefix='adaptive-quality-') as folder:
        pieces = []
        intervals = []
        cursor = 0
        for index, phrase in enumerate(PHRASES):
            target = Path(folder) / f'{index}.wav'
            script = ('Add-Type -AssemblyName System.Speech; '
                      '$v = New-Object System.Speech.Synthesis.SpeechSynthesizer; '
                      f"$v.SetOutputToWaveFile('{target}'); $v.Speak('{phrase}'); $v.Dispose()")
            subprocess.run(['powershell', '-NoProfile', '-Command', script], check=True,
                           capture_output=True, timeout=40)
            speech = decode_bounded(target)
            intervals.append((cursor / SAMPLE_RATE, (cursor + len(speech)) / SAMPLE_RATE))
            pieces.extend((speech, np.zeros(3 * SAMPLE_RATE, dtype=np.float32)))
            cursor += len(speech) + 3 * SAMPLE_RATE
        audio = np.concatenate(pieces)
        model = WhisperModel('small', device='cpu', compute_type='int8', cpu_threads=4)
        for mode in ('standard', 'batch'):
            batched = mode != 'standard'
            runner = BatchedInferencePipeline(model=model) if batched else model
            started = time.monotonic()
            segments = list(transcribe_segments(runner, audio, 'zh', batched=batched))
            render_srt(segments)
            metrics = measure(segments, intervals)
            print(json.dumps({'mode': mode, 'duration': len(audio) / SAMPLE_RATE,
                              'seconds': round(time.monotonic() - started, 2),
                              'reference': PHRASES, 'metrics': metrics,
                              'segments': [[s.start, s.end, s.text] for s in segments]}, ensure_ascii=True), flush=True)
            assert metrics['arithmetic_correct'], f'{mode}: arithmetic mismatch'
            assert metrics['exact_normalized_match'], f'{mode}: transcript mismatch'
            if batched:
                assert metrics['aligned_phrases'] == len(PHRASES), 'batch: phrase alignment mismatch'



if __name__ == '__main__':
    main()
