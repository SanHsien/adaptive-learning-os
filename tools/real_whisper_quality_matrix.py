"""Compare Whisper modes across controlled synthetic educational speech conditions."""
import argparse
import base64
import hashlib
import json
import subprocess
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

from real_whisper_quality_smoke import equations_correct, normalize
from transcribe_local import SAMPLE_RATE, decode_bounded, render_srt, transcribe_segments

# Fixed before inference: assess arithmetic, science and classroom language.
PHRASES = (
    '二加三等於五。七減四等於三。',
    '植物利用陽光進行光合作用。',
    '水在攝氏零度結冰。',
    '三角形的內角和是一百八十度。',
    '地球繞著太陽公轉。',
    '請先閱讀題目，再寫下你的答案。',
)
HELDOUT_PHRASES = (
    '四加五等於九。七減三等於四。',
    '蒸發會使液態水變成水蒸氣。',
    '電流通過導體會產生磁場。',
    '分母相同的分數可以直接相加分子。',
    '月球的引力會影響海洋潮汐。',
    '請比較兩種方法的優點與缺點。',
)
HELDOUT_TERMS = ('蒸發', '磁場', '分母', '潮汐')
HELDOUT_MAP = str.maketrans({
    '九': '9', '發': '发', '會': '会', '態': '态', '變': '变',
    '氣': '气', '電': '电', '過': '过', '體': '体', '產': '产',
    '場': '场', '數': '数', '響': '响', '優': '优', '點': '点',
    '與': '与', '種': '种', '較': '较',
    '導': '导', '兩': '两',
})
CONDITIONS = (
    ('clean', 'Microsoft Hanhan Desktop', 0, None, 0.15),
    ('fast', 'Microsoft Hanhan Desktop', 3, None, 0.15),
    ('noise', 'Microsoft Hanhan Desktop', -2, 15, 0.25),
)
SCRIPT_MAP = str.maketrans({'攝': '摄', '內': '内', '結': '结'})


def canonical(text):
    return normalize(text.translate(SCRIPT_MAP))


def equivalent(text):
    # Only explicit numeric equivalents in this fixture, not fuzzy term matching.
    return canonical(text.replace('一百八十', '180').replace('零', '0'))


def edit_distance(reference, hypothesis):
    previous = list(range(len(hypothesis) + 1))
    for i, left in enumerate(reference, 1):
        current = [i]
        for j, right in enumerate(hypothesis, 1):
            current.append(min(current[-1] + 1, previous[j] + 1,
                               previous[j - 1] + (left != right)))
        previous = current
    return previous[-1]


def quote_ps(value):
    return "'" + str(value).replace("'", "''") + "'"


def winrt_script(path, voice, phrase):
    return (
        "$ErrorActionPreference = 'Stop'; "
        "Add-Type -AssemblyName System.Runtime.WindowsRuntime; "
        "$null = [Windows.Media.SpeechSynthesis.SpeechSynthesizer,Windows.Media.SpeechSynthesis,ContentType=WindowsRuntime]; "
        "$streamType = [Windows.Media.SpeechSynthesis.SpeechSynthesisStream,Windows.Media.SpeechSynthesis,ContentType=WindowsRuntime]; "
        "$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { "
        "$_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 "
        "} | Select-Object -First 1; "
        "$v = New-Object Windows.Media.SpeechSynthesis.SpeechSynthesizer; "
        f"$voices = @([Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices | Where-Object {{ $_.DisplayName -ceq {quote_ps(voice)} -and $_.Language -eq 'zh-TW' }}); "
        "if ($voices.Count -ne 1) { throw 'Expected one matching zh-TW voice' }; "
        "$v.Voice = $voices[0]; "
        "if ($v.Voice.Id -cne $voices[0].Id) { throw 'Unexpected voice' }; "
        f"$op = $v.SynthesizeTextToStreamAsync({quote_ps(phrase)}); "
        "$task = $asTask.MakeGenericMethod($streamType).Invoke($null,@($op)); "
        "$task.Wait(); "
        "$stream = [System.IO.WindowsRuntimeStreamExtensions]::AsStreamForRead($task.Result); "
        f"$file = [IO.File]::Create({quote_ps(path)}); "
        "try { $stream.CopyTo($file) } finally { $file.Dispose(); $stream.Dispose(); $v.Dispose() }"
    )


def synthesize(folder, voice, rate, snr, engine='sapi', phrases=PHRASES):
    import numpy as np

    rng = np.random.default_rng(20261129)
    pieces, intervals = [], []
    cursor = 0
    for index, phrase in enumerate(phrases):
        path = folder / f'{index}.wav'
        script = (
            "$ErrorActionPreference = 'Stop'; "
            'Add-Type -AssemblyName System.Speech; '
            '$v = New-Object System.Speech.Synthesis.SpeechSynthesizer; '
            f'$v.SelectVoice({quote_ps(voice)}); '
            f'if ($v.Voice.Name -cne {quote_ps(voice)}) {{ throw "Unexpected voice" }}; '
            f'$v.Rate={rate}; '
            f'$v.SetOutputToWaveFile({quote_ps(path)}); '
            f'$v.Speak({quote_ps(phrase)}); $v.Dispose()'
        )
        if engine == 'winrt':
            if rate != 0:
                raise ValueError('WinRT fixtures currently require default speech rate')
            script = winrt_script(path, voice, phrase)
        encoded = base64.b64encode(script.encode('utf-16-le')).decode('ascii')
        subprocess.run(['powershell', '-NoProfile', '-EncodedCommand', encoded],
                       check=True, capture_output=True, timeout=40)
        speech = decode_bounded(path)
        if snr is not None:
            noise = rng.standard_normal(len(speech)).astype(np.float32)
            scale = np.sqrt(np.mean(speech ** 2) / np.mean(noise ** 2))
            speech = np.clip(speech + noise * scale * 10 ** (-snr / 20), -1, 1)
        intervals.append((cursor / SAMPLE_RATE, (cursor + len(speech)) / SAMPLE_RATE))
        gap = np.zeros(3 * SAMPLE_RATE, dtype=np.float32)
        pieces.extend((speech, gap))
        cursor += len(speech) + len(gap)
    return np.concatenate(pieces), intervals


def evaluate(segments, intervals, cer_limit, *, heldout=False):
    phrases = HELDOUT_PHRASES if heldout else PHRASES
    terms = HELDOUT_TERMS if heldout else ('攝氏', '內角和', '光合作用', '公轉')
    equations = ('4+5=9', '7-3=4') if heldout else ('2+3=5', '7-4=3')
    def normalize_fixture(text):
        return canonical(text.translate(HELDOUT_MAP)) if heldout else canonical(text)

    def equivalent_fixture(text):
        return normalize_fixture(text) if heldout else equivalent(text)

    if len(intervals) != len(phrases):
        raise ValueError('Expected one interval per reference phrase')
    reference = normalize_fixture(''.join(phrases))
    hypothesis = normalize_fixture(''.join(s.text for s in segments))
    cer = edit_distance(reference, hypothesis) / len(reference)
    aligned = 0
    equivalent_aligned = 0
    phrase_coverage = 0
    equivalent_reference = equivalent_fixture(''.join(phrases))
    equivalent_hypothesis = equivalent_fixture(''.join(s.text for s in segments))
    equivalent_cer = edit_distance(equivalent_reference, equivalent_hypothesis) / len(equivalent_reference)
    for phrase, (start, end) in zip(phrases, intervals):
        nearby = ''.join(s.text for s in segments
                         if s.start >= max(0, start - 1) and s.end <= end + 1)
        aligned += normalize_fixture(phrase) in normalize_fixture(nearby)
        equivalent_aligned += equivalent_fixture(phrase) in equivalent_fixture(nearby)
        phrase_coverage += equivalent_fixture(phrase) in equivalent_hypothesis
    arithmetic_text = ' '.join(s.text for s in segments)
    if heldout:
        arithmetic_text = arithmetic_text.translate(HELDOUT_MAP)
    arithmetic = equations_correct(arithmetic_text, equations)
    term_hits = {term: equivalent_fixture(term) in equivalent_hypothesis
                 for term in terms}
    return {'cer': round(cer, 4), 'cer_limit': cer_limit,
            'arithmetic_correct': arithmetic, 'aligned': aligned,
            'equivalent_cer': round(equivalent_cer, 4),
            'equivalent_aligned': equivalent_aligned,
            'phrase_coverage': phrase_coverage, 'term_hits': term_hits,
            'equivalent_passed': bool(equivalent_cer <= cer_limit and arithmetic
                                      and equivalent_aligned >= 5 and all(term_hits.values())),
            'intervals': intervals,
            'segments': [[s.start, s.end, s.text] for s in segments],
            'total_phrases': len(phrases), 'reference': reference,
            'hypothesis': hypothesis,
            'passed': bool(cer <= cer_limit and arithmetic and aligned >= 5)}


def register_audio(audio, condition, seen):
    digest = hashlib.sha256(audio.tobytes()).hexdigest()
    if digest in seen:
        raise ValueError(f'Duplicate audio: {condition} and {seen[digest]}')
    seen[digest] = condition
    return digest


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', default='small')
    parser.add_argument('--device', choices=('cpu', 'cuda'), default='cpu')
    parser.add_argument('--compute-type', default='int8')
    parser.add_argument('--standard-word-timestamps', action='store_true')
    parser.add_argument('--winrt-voices', action='store_true',
                        help='Compare three independent zh-TW WinRT voices at default rate')
    parser.add_argument('--independent-vad', action='store_true',
                        help='Decode each detected speech span independently')
    parser.add_argument('--heldout', action='store_true', help='Use independent educational phrases')
    return parser.parse_args(argv)


class WordTimestampRunner:
    def __init__(self, model):
        self.model = model

    def transcribe(self, audio, **options):
        return self.model.transcribe(audio, **dict(options, word_timestamps=True))


def independent_vad_segments(model, audio, language, *, batched=False):
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    spans = get_speech_timestamps(audio, VadOptions(
        min_silence_duration_ms=1000, max_speech_duration_s=30, speech_pad_ms=200))
    for span in spans:
        offset = span['start'] / SAMPLE_RATE
        clip = audio[span['start']:span['end']]
        for segment in transcribe_segments(model, clip, language, batched=batched):
            yield SimpleNamespace(start=segment.start + offset, end=segment.end + offset,
                                  text=segment.text)


def main(argv=None):
    from faster_whisper import BatchedInferencePipeline, WhisperModel

    args = parse_args(argv)
    model = WhisperModel(args.model, device=args.device, compute_type=args.compute_type,
                         cpu_threads=4, local_files_only=True)
    standard = WordTimestampRunner(model) if args.standard_word_timestamps else model
    segment_runner = independent_vad_segments if args.independent_vad else transcribe_segments
    outcomes = []
    equivalent_outcomes = []
    seen_audio = {}
    with tempfile.TemporaryDirectory(prefix='adaptive-quality-matrix-') as temp:
        conditions = CONDITIONS
        engine = 'sapi'
        if args.winrt_voices:
            engine = 'winrt'
            conditions = tuple((voice, f'Microsoft {voice}', 0, None, 0.15)
                               for voice in ('Hanhan', 'Yating', 'Zhiwei'))
        for name, voice, rate, snr, cer_limit in conditions:
            audio, intervals = synthesize(Path(temp), voice, rate, snr, engine=engine,
                                          phrases=HELDOUT_PHRASES if args.heldout else PHRASES)
            digest = register_audio(audio, name, seen_audio)
            for mode in ('standard', 'batch'):
                runner = BatchedInferencePipeline(model=model) if mode == 'batch' else standard
                started = time.monotonic()
                segments = list(segment_runner(runner, audio, 'zh', batched=mode == 'batch'))
                render_srt(segments)
                result = evaluate(segments, intervals, cer_limit, heldout=args.heldout)
                outcomes.append(result['passed'])
                equivalent_outcomes.append(result['equivalent_passed'])
                print(json.dumps({'fixture': 'heldout' if args.heldout else 'baseline',
                                  'condition': name, 'voice': voice, 'rate': rate,
                                  'snr_db': snr, 'engine': engine, 'mode': mode, 'audio_sha256': digest,
                                  'model': args.model, 'device': args.device,
                                  'compute_type': args.compute_type,
                                  'word_timestamps': mode == 'batch' or args.standard_word_timestamps,
                                  'independent_vad': args.independent_vad,
                                  'duration': len(audio) / SAMPLE_RATE,
                                  'seconds': round(time.monotonic() - started, 2),
                                  **result}, ensure_ascii=True), flush=True)
    print(f'Quality gates: {sum(outcomes)}/{len(outcomes)}', flush=True)
    print(f'Equivalent quality gates: {sum(equivalent_outcomes)}/{len(equivalent_outcomes)}', flush=True)
    return 0 if all(outcomes) and all(equivalent_outcomes) else 1


if __name__ == '__main__':
    raise SystemExit(main())
