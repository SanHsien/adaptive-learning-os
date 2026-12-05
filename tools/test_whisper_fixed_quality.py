import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace, ModuleType
from unittest.mock import patch

import real_whisper_fixed_quality as quality


class IdentityConverter:
    def convert(self, text):
        return text


class FixedQualityTests(unittest.TestCase):
    def test_score(self):
        self.assertEqual(quality.score('ABC, 123!', 'abc 124', IdentityConverter()),
                         {'errors': 1, 'reference_chars': 6, 'cer': 1 / 6})
        with self.assertRaises(ValueError):
            quality.score(' ... ', 'abc', IdentityConverter())

    def test_parse_srt(self):
        first = '1\n00:00:00,000 --> 00:00:00,400\nabc'
        second = '2\n00:00:00,400 --> 00:00:01,000\ndef'
        self.assertEqual(quality.parse_srt(first + '\n\n' + second, 1), ('abcdef', 2))
        for invalid in ('', first + '\n\n' + second.replace('00:00:00,400', '00:00:00,300'),
                        first + '\n\n' + second.replace('00:00:01,000', '00:00:02,000')):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                quality.parse_srt(invalid, 1)

    def test_cli(self):
        with tempfile.TemporaryDirectory() as directory:
            audio = Path(directory) / 'sample.wav'
            reference = Path(directory) / 'reference.txt'
            audio.write_bytes(b'fixture')
            reference.write_text('abc', encoding='utf-8')
            args = [str(audio), str(reference), '--audio-sha256', quality.sha256(audio),
                    '--reference-sha256', quality.sha256(reference), '--cer-limit', '0.1']
            opencc = ModuleType('opencc')
            opencc.OpenCC = lambda _: IdentityConverter()
            whisper = ModuleType('faster_whisper')
            whisper.WhisperModel = lambda *a, **kw: object()
            with patch.dict('sys.modules', {'opencc': opencc, 'faster_whisper': whisper}), \
                    patch('importlib.metadata.version', return_value='test'), \
                    patch.object(quality, 'decode_bounded', return_value=range(quality.SAMPLE_RATE)) as decode, \
                    patch.object(quality, 'transcribe_segments') as transcribe:
                for hypothesis, expected in [('abc', 0), ('xyz', 1)]:
                    transcribe.return_value = [SimpleNamespace(start=0.1, end=0.9, text=hypothesis)]
                    output = io.StringIO()
                    with contextlib.redirect_stdout(output):
                        self.assertEqual(quality.main(args), expected)
                    self.assertEqual(json.loads(output.getvalue())['passed'], expected == 0)
                transcribe.return_value = [SimpleNamespace(start=0.1, end=1.5, text='abc')]
                with self.assertRaisesRegex(ValueError, 'beyond audio duration'):
                    quality.main(args)
                decode.reset_mock()
                audio.write_bytes(b'changed')
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                    quality.main(args)
                decode.assert_not_called()


if __name__ == '__main__':
    unittest.main()
