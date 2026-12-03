"""Optional offline-media transcription companion. Audio stays on the local host."""

import argparse
import io
import json
import os
import platform
import sys
from pathlib import Path
from types import SimpleNamespace


SUPPORTED = {'.mp3', '.wav', '.m4a', '.mp4', '.webm'}
MAX_BYTES = 100 * 1024 * 1024
MAX_AUDIO_SECONDS = 3600
SAMPLE_RATE = 16000
INFERENCE_CHUNK_SECONDS = 120
MAX_SRT_CHARS = 100000
MAX_SRT_BYTES = 400000
LIMIT_EXIT_CODE = 75


class TranscriptionLimitError(ValueError):
    pass


def validate_iso_boxes(media):
    """Check top-level ISO BMFF box bounds without reading payloads."""
    end = media.seek(0, io.SEEK_END)
    offset = 0
    while offset < end:
        media.seek(offset)
        header = media.read(8)
        if len(header) != 8:
            raise ValueError('MP4/M4A 區塊標頭截斷')
        size = int.from_bytes(header[:4], 'big')
        minimum = 8
        if size == 1:
            extended = media.read(8)
            if len(extended) != 8:
                raise ValueError('MP4/M4A 延伸區塊標頭截斷')
            size = int.from_bytes(extended, 'big')
            minimum += 8
        elif size == 0:
            size = end - offset
        if header[4:8] == b'uuid':
            minimum += 16
        if size < minimum or size > end - offset:
            raise ValueError('MP4/M4A 區塊長度無效或檔案截斷')
        offset += size


def read_ebml_vint(media, *, element_id=False):
    first = media.read(1)
    if not first or first == b'\x00':
        raise ValueError('WebM 區塊標頭無效或截斷')
    width = 9 - first[0].bit_length()
    rest = media.read(width - 1)
    if len(rest) != width - 1 or (element_id and width > 4):
        raise ValueError('WebM 區塊標頭無效或截斷')
    value = int.from_bytes(first + rest, 'big')
    if element_id:
        return value
    value &= (1 << (7 * width)) - 1
    return None if value == (1 << (7 * width)) - 1 else value


def validate_webm_bounds(media):
    """Check EBML and Segment child bounds, including streaming segments."""
    end = media.seek(0, io.SEEK_END)
    media.seek(0)

    def check_elements(boundary, in_segment=False):
        while media.tell() < boundary:
            element = read_ebml_vint(media, element_id=True)
            size = read_ebml_vint(media)
            if media.tell() > boundary or (size is not None and size > boundary - media.tell()):
                raise ValueError('WebM 宣告長度超過實際檔案，影音已截斷')
            if not in_segment and element == 0x18538067:
                segment_end = boundary if size is None else media.tell() + size
                check_elements(segment_end, in_segment=True)
            elif size is None:
                if in_segment and element == 0x1F43B675:
                    # A streaming Cluster may end implicitly at the next Segment child.
                    # Check its immediate elements until that boundary or EOF.
                    return check_streaming_clusters(boundary)
                raise ValueError('WebM 區塊長度無效')
            else:
                media.seek(size, io.SEEK_CUR)

    def check_streaming_clusters(boundary):
        while media.tell() < boundary:
            element = read_ebml_vint(media, element_id=True)
            size = read_ebml_vint(media)
            if media.tell() > boundary or (size is not None and size > boundary - media.tell()):
                raise ValueError('WebM 宣告長度超過實際檔案，影音已截斷')
            if size is None:
                if element != 0x1F43B675:
                    raise ValueError('WebM 區塊長度無效')
            else:
                media.seek(size, io.SEEK_CUR)

    check_elements(end)


def validate_mp3_declared_length(media):
    """Reject a first-frame Xing/Info byte count exceeding the remaining file."""
    end = media.seek(0, io.SEEK_END)
    media.seek(0)
    tag = media.read(10)
    offset = 0
    if tag[:3] == b'ID3':
        if len(tag) != 10 or any(byte & 0x80 for byte in tag[6:10]):
            raise ValueError('MP3 ID3 標頭無效或截斷')
        offset = 10 + sum(byte << (7 * (3 - index)) for index, byte in enumerate(tag[6:10]))
        if tag[3] == 4 and tag[5] & 0x10:
            offset += 10
        if offset > end:
            raise ValueError('MP3 ID3 宣告長度超過實際檔案，音訊已截斷')
    media.seek(offset)
    frame = media.read(4)
    if len(frame) != 4 or frame[0] != 0xff or frame[1] & 0xe0 != 0xe0:
        return
    version = (frame[1] >> 3) & 3
    layer = (frame[1] >> 1) & 3
    if version == 1 or layer != 1:
        return
    # Only inspect the conventional first-frame metadata position.
    mono = frame[3] >> 6 == 3
    side_info = (17 if mono else 32) if version == 3 else (9 if mono else 17)
    crc = 0 if frame[1] & 1 else 2
    media.seek(offset + 4 + crc + side_info)
    marker = media.read(8)
    if len(marker) != 8 or marker[:4] not in (b'Xing', b'Info'):
        return
    flags = int.from_bytes(marker[4:], 'big')
    if flags & 1:
        media.read(4)  # Optional frame count precedes byte count.
    if flags & 2:
        count = media.read(4)
        if len(count) != 4 or int.from_bytes(count, 'big') > end - offset:
            raise ValueError('MP3 宣告長度超過實際檔案，音訊已截斷')


def decode_bounded(source, max_seconds=MAX_AUDIO_SECONDS):
    """Decode mono PCM incrementally; enforce actual samples, not metadata."""
    import av
    import numpy as np

    # RIFF/WAVE can end on a complete PCM packet without a corruption flag.
    with Path(source).open('rb') as media:
        header = media.read(12)
        if header[:4] == b'RIFF' and header[8:12] == b'WAVE':
            declared_size = int.from_bytes(header[4:8], 'little') + 8
            if declared_size > media.seek(0, io.SEEK_END):
                raise ValueError('WAV 宣告長度超過實際檔案，音訊已截斷')
        if header[4:8] == b'ftyp':
            validate_iso_boxes(media)
        if header[:4] == b'\x1a\x45\xdf\xa3':
            validate_webm_bounds(media)
        if Path(source).suffix.lower() == '.mp3':
            validate_mp3_declared_length(media)
    resampler = av.AudioResampler(format='s16', layout='mono', rate=SAMPLE_RATE)
    limit = max_seconds * SAMPLE_RATE * 2
    with io.BytesIO() as buffer, av.open(str(source), mode='r') as container:
        def append_frames(frames):
            for frame in frames:
                if buffer.tell() + frame.samples * 2 > limit:
                    raise TranscriptionLimitError('音訊超過 60 分鐘，請分段轉錄')
                buffer.write(frame.to_ndarray().tobytes())

        if not container.streams.audio:
            raise ValueError('影音沒有可解碼的音訊')
        stream = container.streams.audio[0]
        # Linux cgroup PID budgets also count native decoder threads.
        if sys.platform.startswith('linux'):
            stream.codec_context.thread_count = 1
        for packet in container.demux(stream):
            if packet.is_corrupt:
                raise ValueError('影音音訊資料損毀或截斷')
            for frame in packet.decode():
                if frame.is_corrupt:
                    raise ValueError('影音音訊資料損毀或截斷')
                frame.pts = None
                append_frames(resampler.resample(frame))
        append_frames(resampler.resample(None))
        if not buffer.tell():
            raise ValueError('影音沒有可解碼的音訊')
        return np.frombuffer(buffer.getvalue(), dtype=np.int16).astype(np.float32) / 32768.0


def timestamp(seconds):
    if not isinstance(seconds, (int, float)) or not 0 <= seconds < 24 * 3600:
        raise ValueError('無效的字幕時間碼（影片長度需小於 24 小時）')
    millis = round(seconds * 1000)
    hours, remainder = divmod(millis, 3600000)
    minutes, remainder = divmod(remainder, 60000)
    secs, milliseconds = divmod(remainder, 1000)
    return f'{hours:02}:{minutes:02}:{secs:02},{milliseconds:03}'


def render_srt(segments):
    blocks = []
    chars = size = 0
    previous_end = 0
    for segment in segments:
        start, end, words = segment.start, segment.end, segment.text.strip()
        if not words:
            continue
        if end <= start:
            raise ValueError('辨識結果時間碼無效')
        start_text, end_text = timestamp(start), timestamp(end)
        start_ms, end_ms = round(start * 1000), round(end * 1000)
        if start_ms < previous_end or end_ms <= start_ms:
            raise ValueError('辨識結果字幕時間碼重疊或精度不足')
        previous_end = end_ms
        # Avoid allowing model text to mimic extra SRT cues.
        words = ' '.join(words.split())
        block = f'{len(blocks) + 1}\n{start_text} --> {end_text}\n{words}'
        separator = 2 if blocks else 1  # Include the final newline.
        chars += len(block) + separator
        size += len(block.encode('utf-8')) + separator
        if chars > MAX_SRT_CHARS or size > MAX_SRT_BYTES:
            raise TranscriptionLimitError('逐字稿過長，請分段轉錄')
        blocks.append(block)
    if not blocks:
        raise ValueError('沒有辨識到語音，未產生逐字稿')
    return '\n\n'.join(blocks) + '\n'


def diagnostic_threads(phase):
    """Report native thread counts only during explicitly enabled Linux diagnostics."""
    if os.environ.get('ADAPTIVE_DIAGNOSTIC_THREAD_COUNTS') != '1' or not sys.platform.startswith('linux'):
        return
    for line in Path('/proc/self/status').read_text(encoding='ascii').splitlines():
        if line.startswith('Threads:'):
            import time
            snapshot = {'diagnostic': 'thread_counts', 'phase': phase,
                        'threads': int(line.split()[1]), 'epoch_seconds': time.time()}
            try:
                for entry in Path('/proc/self/cgroup').read_text(encoding='ascii').splitlines():
                    if entry.startswith('0::'):
                        group = Path('/sys/fs/cgroup') / entry[3:].lstrip('/')
                        snapshot['pids_events'] = dict(
                            (key, int(value)) for key, value in
                            (row.split() for row in (group / 'pids.events').read_text(
                                encoding='ascii').splitlines()))
                        break
            except OSError:
                snapshot['pids_events'] = None
            print(json.dumps(snapshot), file=sys.stderr, flush=True)
            return
    raise RuntimeError('Linux process thread count unavailable')


def isolated_vad_spans(audio):
    """Run the same bounded VAD window in a fresh, sequential child process."""
    import subprocess

    code = (
        "import json, sys, numpy as np; "
        "from faster_whisper.vad import VadOptions, get_speech_timestamps; "
        "audio = np.frombuffer(sys.stdin.buffer.read(), dtype=np.float32); "
        "spans = get_speech_timestamps(audio, VadOptions("
        "min_silence_duration_ms=1000, max_speech_duration_s=30, speech_pad_ms=200)); "
        "print(json.dumps([{'start': int(s['start']), 'end': int(s['end'])} for s in spans]))"
    )
    completed = subprocess.run(
        [sys.executable, "-c", code], input=audio.tobytes(),
        stdout=subprocess.PIPE, check=True,
    )
    spans = json.loads(completed.stdout)
    if not isinstance(spans, list) or any(
        not isinstance(span, dict) or set(span) != {'start', 'end'} or
        type(span['start']) is not int or type(span['end']) is not int or
        not 0 <= span['start'] < span['end'] <= len(audio)
        for span in spans
    ):
        raise ValueError('Invalid isolated VAD speech spans')
    return spans


def arm64_cpu_batch(device, batched):
    return (device == 'cpu' and batched and sys.platform.startswith('linux')
            and platform.machine().lower() in ('aarch64', 'arm64'))


def transcribe_segments(model, audio, language, *, batched=False, device='cpu'):
    """Limit feature extraction memory while preserving the global timeline."""
    chunk_samples = INFERENCE_CHUNK_SECONDS * SAMPLE_RATE
    for offset in range(0, len(audio), chunk_samples):
        chunk = audio[offset:offset + chunk_samples]
        options = {'language': language, 'vad_filter': True}
        if batched:
            diagnostic_threads('before_vad')
            if (sys.platform.startswith('linux') and
                    os.environ.get('ADAPTIVE_DIAGNOSTIC_ISOLATED_VAD',
                                   '1' if arm64_cpu_batch(device, batched) else '0') == '1'):
                spans = isolated_vad_spans(chunk)
            else:
                from faster_whisper.vad import VadOptions, get_speech_timestamps
                spans = get_speech_timestamps(chunk, VadOptions(
                    min_silence_duration_ms=1000, max_speech_duration_s=30, speech_pad_ms=200))
            diagnostic_threads('after_vad')
            clips = []
            for span in spans:
                for start_sample in range(span['start'], span['end'], 30 * SAMPLE_RATE):
                    end_sample = min(span['end'], start_sample + 30 * SAMPLE_RATE)
                    clips.append({'start': start_sample / SAMPLE_RATE, 'end': end_sample / SAMPLE_RATE})
            if not clips:
                continue
            batch_size = os.environ.get('ADAPTIVE_DIAGNOSTIC_BATCH_SIZE', '2')
            if batch_size not in ('2', '4'):
                raise ValueError('Unsupported diagnostic batch size')
            beam_size = os.environ.get('ADAPTIVE_DIAGNOSTIC_BEAM_SIZE')
            if beam_size is not None:
                if beam_size not in ('3', '5'):
                    raise ValueError('Unsupported diagnostic beam size')
                options['beam_size'] = int(beam_size)
            options.update(batch_size=int(batch_size), clip_timestamps=clips,
                           word_timestamps=True, without_timestamps=False)
        diagnostic_threads('before_transcribe')
        segments, _ = model.transcribe(chunk, **options)
        diagnostic_threads('after_transcribe')
        offset_seconds = offset / SAMPLE_RATE
        chunk_end = (offset + len(chunk)) / SAMPLE_RATE
        previous_end = offset_seconds
        pending = None
        first_segment = True
        for segment in segments:
            if first_segment:
                diagnostic_threads('first_segment')
                first_segment = False
            if not segment.text.strip():
                continue
            start = max(previous_end, offset_seconds + segment.start)
            end = min(chunk_end, offset_seconds + segment.end)
            if round(end * 1000) <= round(start * 1000):
                # Word alignment can emit text with a zero-duration timestamp.
                # Retain it in the adjacent cue rather than inventing a time range.
                if (batched and pending is not None and
                        0 <= segment.start <= segment.end <= len(chunk) / SAMPLE_RATE and
                        round((offset_seconds + segment.start) * 1000) == round(end * 1000) and
                        round(end * 1000) >= round(previous_end * 1000)):
                    pending.text += ' ' + segment.text
                    pending.end = max(pending.end, end)
                    previous_end = pending.end
                    continue
                # Batched word alignment can place a zero-length trailing cue
                # in the padding of a 30-second model input. Keep its text in
                # the preceding valid cue without extending its timestamp.
                if (batched and pending is not None and
                        len(chunk) / SAMPLE_RATE < segment.start == segment.end <= 30):
                    pending.text += ' ' + segment.text
                    continue
                raise ValueError('辨識結果超出音訊區間或字幕時間碼無效')
            if pending is not None:
                yield pending
            pending = SimpleNamespace(start=start, end=end, text=segment.text)
            previous_end = end
        if pending is not None:
            yield pending


def independent_vad_segments(model, audio, language, *, batched=False, device='cpu'):
    """Detect speech within bounded windows and preserve absolute cue times."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    window = INFERENCE_CHUNK_SECONDS * SAMPLE_RATE
    options = VadOptions(min_silence_duration_ms=1000,
                         max_speech_duration_s=30, speech_pad_ms=200)
    for offset in range(0, len(audio), window):
        chunk = audio[offset:offset + window]
        for span in get_speech_timestamps(chunk, options):
            start, end = span['start'], span['end']
            if not 0 <= start < end <= len(chunk):
                raise ValueError('Invalid speech span')
            absolute = (offset + start) / SAMPLE_RATE
            for segment in transcribe_segments(model, chunk[start:end], language, batched=batched, device=device):
                yield SimpleNamespace(start=segment.start + absolute,
                                      end=segment.end + absolute, text=segment.text)


def transcribe(input_path, output_path, model_name='small', language='zh', device='cpu', *, batched=False):
    source = Path(input_path).resolve(strict=True)
    target = Path(output_path).resolve()
    if not source.is_file() or source.suffix.lower() not in SUPPORTED:
        raise ValueError('僅支援 MP3、WAV、M4A、MP4、WebM')
    if not 0 < source.stat().st_size <= MAX_BYTES:
        raise ValueError('影音必須為 1 至 100 MB 內的非空檔案')
    if target.exists():
        raise FileExistsError('輸出檔已存在；請更換 --output，避免覆寫教材')
    if target == source or target.suffix.lower() != '.srt':
        raise ValueError('輸出必須是另一個 .srt 檔案')
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise RuntimeError('請先安裝本機語音辨識套件：python -m pip install faster-whisper') from exc
    diagnostic_threads('before_decode')
    audio = decode_bounded(source)
    diagnostic_threads('after_decode')
    model_options = {'device': device, 'compute_type': 'int8'}
    if device == 'cpu' and sys.platform.startswith('linux'):
        compute_type = os.environ.get('ADAPTIVE_DIAGNOSTIC_CPU_COMPUTE_TYPE', 'int8')
        if compute_type not in ('int8', 'float32'):
            raise ValueError('Unsupported diagnostic CPU compute type')
        model_options['compute_type'] = compute_type
        # cgroup pids.max includes native inference and runtime helper threads.
        single_thread = os.environ.get('ADAPTIVE_DIAGNOSTIC_CPU_SINGLE_THREAD',
                                       '0' if arm64_cpu_batch(device, batched) else '1')
        model_options['cpu_threads'] = 2 if single_thread == '0' else 1
    elif batched and device == 'cpu':
        model_options['cpu_threads'] = 4
    if (batched and device == 'cpu' and sys.platform.startswith('linux') and
            os.environ.get('ADAPTIVE_DIAGNOSTIC_PRELOAD_VAD') == '1'):
        from faster_whisper.vad import get_vad_model
        diagnostic_threads('before_vad_preload')
        get_vad_model()
        diagnostic_threads('after_vad_preload')
    diagnostic_threads('before_model')
    model = WhisperModel(model_name, **model_options)
    diagnostic_threads('after_model')
    if batched:
        from faster_whisper import BatchedInferencePipeline
        if os.environ.get('ADAPTIVE_DIAGNOSTIC_THREAD_COUNTS') == '1' and sys.platform.startswith('linux'):
            from functools import wraps

            def trace_method(method, phase):
                @wraps(method)
                def traced(*args, **kwargs):
                    diagnostic_threads('before_' + phase)
                    try:
                        return method(*args, **kwargs)
                    finally:
                        diagnostic_threads('after_' + phase)
                return traced

            model.encode = trace_method(model.encode, 'encode')
            model.find_alignment = trace_method(model.find_alignment, 'alignment')
        model = BatchedInferencePipeline(model=model)
        if os.environ.get('ADAPTIVE_DIAGNOSTIC_THREAD_COUNTS') == '1' and sys.platform.startswith('linux'):
            model.generate_segment_batched = trace_method(model.generate_segment_batched, 'generate_batch')
    runner = independent_vad_segments if os.environ.get('ADAPTIVE_DIAGNOSTIC_INDEPENDENT_VAD') == '1' else transcribe_segments
    result = render_srt(runner(model, audio, language, batched=batched, device=device))
    diagnostic_threads('after_render')
    # Exclusive create prevents overwriting a file created concurrently.
    with target.open('x', encoding='utf-8', newline='\n') as handle:
        handle.write(result)
    return target


def main():
    parser = argparse.ArgumentParser(description='本機 Whisper 轉錄：音訊不會上傳，模型首次執行可能下載')
    parser.add_argument('input', help='本機 MP3/WAV/M4A/MP4/WebM（上限 100 MB）')
    parser.add_argument('--output', help='輸出的 SRT 路徑，預設與影音同名')
    parser.add_argument('--model', default='small', help='模型名稱或已下載的本機模型資料夾')
    parser.add_argument('--language', default='zh', help='語言代碼，預設 zh')
    parser.add_argument('--device', default='cpu', choices=('cpu', 'cuda'))
    parser.add_argument('--batched', action='store_true', help='Experimental batched inference')
    args = parser.parse_args()
    source = Path(args.input)
    try:
        if sys.platform == 'darwin' and os.environ.get('ADAPTIVE_MACOS_CONTAINED') == '1':
            import ctypes
            import resource
            lib = ctypes.CDLL('/usr/lib/libsandbox.dylib')
            lib.sandbox_init.argtypes = [ctypes.c_char_p, ctypes.c_uint64, ctypes.POINTER(ctypes.c_char_p)]
            lib.sandbox_init.restype = ctypes.c_int
            error = ctypes.c_char_p()
            if lib.sandbox_init(b'(version 1) (allow default) (deny process-fork)', 0, ctypes.byref(error)):
                raise TranscriptionLimitError('macOS worker sandbox initialization failed')
            resource.setrlimit(resource.RLIMIT_CPU, (14400, 14400))
        result = transcribe(source, args.output or source.with_suffix('.srt'), args.model, args.language, args.device, batched=args.batched)
    except TranscriptionLimitError as exc:
        parser.exit(LIMIT_EXIT_CODE, str(exc) + '\n')
    print(f'逐字稿已產生：{result}（請校對後匯入正確家人及科目）')


if __name__ == '__main__':
    if os.environ.get('ADAPTIVE_DIAGNOSTIC_PHASE_TIMING') == '1':
        import cProfile
        import json
        import pstats
        profile = cProfile.Profile()
        try:
            profile.runcall(main)
        finally:
            stats = pstats.Stats(profile)
            names = {'decode_bounded', 'get_speech_timestamps', 'extract_features',
                     '__call__', 'encode', 'generate_segment_batched', 'add_word_timestamps',
                     'find_alignment', 'transcribe_segments', 'transcribe', 'render_srt'}
            phases = []
            for (filename, _line, name), (primitive, calls, own, total, _) in stats.stats.items():
                module = Path(filename).name
                if (name in names and module in {'transcribe_local.py', 'transcribe.py',
                                                'vad.py', 'feature_extractor.py'}) or (
                        'ctranslate2' in name.lower()):
                    phases.append({'module': module, 'function': name, 'calls': calls,
                                   'own_seconds': round(own, 3), 'cumulative_seconds': round(total, 3)})
            print(json.dumps({'diagnostic': 'phase_timing', 'profile_seconds': round(stats.total_tt, 3),
                              'phases': sorted(phases, key=lambda row: -row['cumulative_seconds'])}),
                  file=sys.stderr, flush=True)
    else:
        main()
