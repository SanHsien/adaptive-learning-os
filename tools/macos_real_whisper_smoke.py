"""Real synthetic speech inference through the macOS production launcher."""

import json
import sys
import tempfile
import time
import wave
from pathlib import Path

from local_server import ROOT, launch_worker, stop_process_tree
from real_whisper_inference_cancel_smoke import synthetic_audio
from real_whisper_resource_smoke import validate_timeline


def main():
    if sys.platform != 'darwin':
        raise RuntimeError('macOS runner required')
    with tempfile.TemporaryDirectory(prefix='adaptive-macos-whisper-') as directory:
        source = Path(directory) / 'synthetic.wav'
        target = Path(directory) / 'output.srt'
        synthetic_audio(source, 45)
        with wave.open(str(source), 'rb') as audio:
            duration = audio.getnframes() / audio.getframerate()
        command = [sys.executable, str(ROOT / 'tools' / 'transcribe_local.py'),
                   str(source), '--output', str(target), '--model', 'small']
        started = time.monotonic()
        worker = launch_worker(command)
        try:
            code = worker.wait(timeout=600)
            if code != 0:
                raise RuntimeError(f'Whisper worker exited {code}')
            cues, end = validate_timeline(target, duration)
        finally:
            stop_process_tree(worker)
        if worker._supervisor.poll() is None:
            raise RuntimeError('Supervisor remains active')
        result = {'result': 'PASS', 'audio_seconds': duration, 'cues': cues,
                  'last_cue_seconds': end, 'wall_seconds': round(time.monotonic() - started, 2),
                  'supervisor_exited': True}
    if Path(directory).exists():
        raise RuntimeError('Temporary directory still exists')
    result['temporary_directory_removed'] = True
    print(json.dumps(result), flush=True)


if __name__ == '__main__':
    main()
