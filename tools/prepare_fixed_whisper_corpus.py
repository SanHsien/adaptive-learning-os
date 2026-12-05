"""Reconstruct the pinned public evaluation fixture in a caller-owned directory."""

import argparse
import hashlib
import io
import wave
from pathlib import Path

DATASET = 'ky552/ML2021_ASR_ST'
REVISION = '1e121cc419e87eed7d4825400baa06f102931944'
SHARD = 'data/test-00000-of-00009-a68bdaee24ba3e59.parquet'
SHARD_SHA256 = '4c15e23b0ccdbf39e1ac99613ac508112f1f063a838d0b5fbd1c2ec5e6eb717a'
AUDIO_SHA256 = '1f2bfa7d1c9590b7b0d1db75ed6c92b6fcfc491490f63d3190d1a80c4c068730'
REFERENCE_SHA256 = '547e641b1c363d91ef1e5e6bdc8ddf42a4930c20c4443343c4ccd2c93623776d'


def reconstruct(rows):
    import av
    import numpy as np

    if len(rows) != 20:
        raise ValueError('Expected exactly twenty test rows')
    clips = []
    for row in rows:
        with av.open(io.BytesIO(row['audio']['bytes'])) as source:
            frames = []
            for frame in source.decode(audio=0):
                if (frame.sample_rate != 16000 or len(frame.layout.channels) != 2
                        or frame.format.name != 'flt'):
                    raise ValueError('Unexpected source PCM format')
                stereo = frame.to_ndarray().reshape(-1, 2).astype(np.float64)
                if not np.isfinite(stereo).all():
                    raise ValueError('Non-finite source PCM sample')
                # Explicit averaging and ties-to-even rounding avoid architecture-
                # dependent FFmpeg downmix and integer conversion routines.
                mono = (stereo[:, 0] + stereo[:, 1]) * 0.5
                pcm = np.clip(np.rint(mono * 32768), -32768, 32767)
                frames.append(pcm.astype('<i2').tobytes())
            clips.append(b''.join(frames))
    output = io.BytesIO()
    with wave.open(output, 'wb') as wav:
        wav.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
        wav.writeframes((b'\0' * 8000).join(clips))
    reference = ('\n'.join(row['transcription'] for row in rows) + '\n').encode('utf-8')
    audio = output.getvalue()
    for name, data, expected in (('audio', audio, AUDIO_SHA256),
                                 ('reference', reference, REFERENCE_SHA256)):
        actual = hashlib.sha256(data).hexdigest()
        if actual != expected:
            raise ValueError(f'Reconstructed {name} SHA-256 mismatch: {actual}')
    return audio, reference


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    from huggingface_hub import hf_hub_download
    from pyarrow.parquet import ParquetFile

    shard = Path(hf_hub_download(DATASET, SHARD, repo_type='dataset', revision=REVISION))
    with shard.open('rb') as stream:
        if hashlib.file_digest(stream, 'sha256').hexdigest() != SHARD_SHA256:
            raise ValueError('Source shard SHA-256 mismatch')
    rows = next(ParquetFile(shard).iter_batches(batch_size=20,
                                             columns=['audio', 'transcription'])).to_pylist()
    audio, reference = reconstruct(rows)
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / 'fixed.wav').write_bytes(audio)
    (args.output / 'reference.txt').write_bytes(reference)
    print('Pinned fixture SHA-256 checks passed')


if __name__ == '__main__':
    main()
