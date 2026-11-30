import unittest
from unittest.mock import patch
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

from real_whisper_quality_matrix import PHRASES, HELDOUT_PHRASES, edit_distance, equivalent, evaluate, register_audio, synthesize, parse_args, WordTimestampRunner, independent_vad_segments

from real_whisper_quality_smoke import equations_correct


class QualityMatrixTests(unittest.TestCase):
    def test_equation_boundaries(self):
        expected = ('4+5=9', '7-3=4')
        self.assertTrue(equations_correct('4 + 5 = 9. 7 - 3 = 4.', expected))
        for wrong in ('4+5=90', '14+5=9', '4+5=9.5', '4+5=9+1'):
            with self.subTest(wrong=wrong):
                self.assertFalse(equations_correct(wrong + '. 7-3=4.', expected))

    def test_arithmetic_preserves_segment_boundaries(self):
        intervals = [(i * 5, i * 5 + 2) for i in range(len(HELDOUT_PHRASES))]
        segments = [SimpleNamespace(start=start, end=end, text=phrase)
                    for phrase, (start, end) in zip(HELDOUT_PHRASES, intervals)]
        segments[:1] = [SimpleNamespace(start=0, end=1, text='4+5=9'),
                        SimpleNamespace(start=1, end=2, text='7-3=4')]
        self.assertTrue(evaluate(segments, intervals, 0.15, heldout=True)['arithmetic_correct'])
        for wrong in ('4+5=90', '4+5=9.5', '4+5=9+1', '4+5=97-3=4', '4+5=9. 4+5=9'):
            with self.subTest(wrong=wrong):
                segments[0].text = wrong
                self.assertFalse(evaluate(segments, intervals, 0.15, heldout=True)['arithmetic_correct'])
        segments[0].text = '4+5='
        segments[1].text = '9. 7-3=4'
        self.assertTrue(evaluate(segments, intervals, 0.15, heldout=True)['arithmetic_correct'])

    def test_matrix_configuration_defaults_and_overrides(self):
        defaults = parse_args([])
        self.assertEqual((defaults.model, defaults.device, defaults.compute_type),
                         ('small', 'cpu', 'int8'))
        self.assertFalse(defaults.standard_word_timestamps)
        self.assertFalse(defaults.winrt_voices)
        self.assertTrue(parse_args(["--winrt-voices"]).winrt_voices)
        args = parse_args(['--model', 'medium', '--device', 'cuda',
                           '--compute-type', 'int8_float16', '--standard-word-timestamps'])
        self.assertEqual((args.model, args.device, args.compute_type),
                         ('medium', 'cuda', 'int8_float16'))
        self.assertTrue(args.standard_word_timestamps)

    def test_independent_vad_restores_global_offsets(self):
        from transcribe_local import SAMPLE_RATE
        audio = [0] * (5 * SAMPLE_RATE)
        spans = [{'start': SAMPLE_RATE, 'end': 2 * SAMPLE_RATE},
                 {'start': 3 * SAMPLE_RATE, 'end': 4 * SAMPLE_RATE}]
        vad = SimpleNamespace(VadOptions=lambda **options: options,
                              get_speech_timestamps=lambda audio, options: spans)
        with patch.dict(sys.modules, {'faster_whisper.vad': vad}), \
                patch('real_whisper_quality_matrix.transcribe_segments',
                      side_effect=lambda *a, **kw: iter([SimpleNamespace(start=0.1, end=0.9, text='cue')])) as run:
            result = list(independent_vad_segments(None, audio, 'zh', batched=True))
        self.assertEqual([(x.start, x.end) for x in result], [(1.1, 1.9), (3.1, 3.9)])
        self.assertEqual(run.call_count, 2)
        self.assertTrue(all(call.kwargs['batched'] for call in run.call_args_list))
        self.assertFalse(parse_args([]).independent_vad)
        self.assertTrue(parse_args(['--independent-vad']).independent_vad)

    def test_word_timestamp_runner_preserves_other_options(self):
        model = SimpleNamespace(transcribe=lambda audio, **kw: (audio, kw))
        self.assertEqual(WordTimestampRunner(model).transcribe('audio', language='zh', vad_filter=True),
                         ('audio', {'language': 'zh', 'vad_filter': True, 'word_timestamps': True}))

    def test_duplicate_audio_is_rejected(self):
        seen = {}
        audio = SimpleNamespace(tobytes=lambda: b'first fixture')
        digest = register_audio(audio, 'first', seen)
        self.assertEqual(seen[digest], 'first')
        with self.assertRaisesRegex(ValueError, 'Duplicate audio: second and first'):
            register_audio(audio, 'second', seen)
        distinct = SimpleNamespace(tobytes=lambda: b'different fixture')
        self.assertNotEqual(register_audio(distinct, 'third', seen), digest)

    @unittest.skipUnless(sys.platform == 'win32' and shutil.which('powershell'),
                         'requires Windows PowerShell speech engine')
    def test_unavailable_voice_stops_before_audio_is_written(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(subprocess.CalledProcessError):
                synthesize(Path(folder), 'AdaptiveLearningMissingVoice-20261129', 0, None)
            self.assertEqual(list(Path(folder).iterdir()), [])

    @unittest.skipUnless(sys.platform == 'win32' and shutil.which('powershell'),
                         'requires Windows PowerShell speech engine')
    def test_unavailable_winrt_voice_stops_before_audio_is_written(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(subprocess.CalledProcessError):
                synthesize(Path(folder), 'AdaptiveLearningMissingVoice-20261129',
                           0, None, engine='winrt')
            self.assertEqual(list(Path(folder).iterdir()), [])

    def test_winrt_rejects_unsupported_rate(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(ValueError, 'default speech rate'):
                synthesize(Path(folder), 'Microsoft Hanhan', 3, None, engine='winrt')
            self.assertEqual(list(Path(folder).iterdir()), [])

    def test_numeric_equivalence_preserves_wrong_values_and_terms(self):
        self.assertEqual(equivalent('攝氏零度'), equivalent('摄氏0度'))
        self.assertEqual(equivalent('一百八十度'), equivalent('180度'))
        self.assertNotEqual(equivalent('一百八十度'), equivalent('181度'))
        self.assertNotEqual(equivalent('攝氏'), equivalent('設施'))
        self.assertEqual(edit_distance('abc', 'adc'), 1)

    def test_equivalent_gate_preserves_term_and_alignment_requirements(self):
        intervals = [(i * 5, i * 5 + 2) for i in range(len(PHRASES))]
        segments = [SimpleNamespace(start=start, end=end, text=phrase)
                    for phrase, (start, end) in zip(PHRASES, intervals)]
        segments[2].text = segments[2].text.replace('零', '0')
        segments[3].text = segments[3].text.replace('一百八十', '180')
        result = evaluate(segments, intervals, 0.15)
        self.assertTrue(result['equivalent_passed'])
        self.assertEqual(result['equivalent_cer'], 0)
        segments[2].text = segments[2].text.replace('攝氏', '設施')
        self.assertFalse(evaluate(segments, intervals, 0.15)['equivalent_passed'])
        segments[2].text = PHRASES[2]
        segments[0].end += 2
        segments[1].end += 2
        self.assertFalse(evaluate(segments, intervals, 0.15)['equivalent_passed'])

    def test_heldout_script_variants_preserve_real_word_errors(self):
        intervals = [(i * 5, i * 5 + 2) for i in range(len(HELDOUT_PHRASES))]
        segments = [SimpleNamespace(start=start, end=end, text=phrase)
                    for phrase, (start, end) in zip(HELDOUT_PHRASES, intervals)]
        segments[2].text = segments[2].text.replace('\u5c0e', '\u5bfc')
        segments[5].text = segments[5].text.replace('\u5169', '\u4e24')
        result = evaluate(segments, intervals, 0.15, heldout=True)
        self.assertEqual(result['cer'], 0)
        self.assertEqual(result['aligned'], 6)
        segments[1].text = segments[1].text.replace('\u6c23', '\u6c7d')
        result = evaluate(segments, intervals, 0.15, heldout=True)
        self.assertGreater(result['cer'], 0)
        self.assertEqual(result['aligned'], 5)
        segments[2].start -= 3
        self.assertFalse(evaluate(segments, intervals, 0.15, heldout=True)['equivalent_passed'])

    def test_heldout_fixture_requires_correct_equations_terms_and_alignment(self):
        self.assertFalse(parse_args([]).heldout)
        self.assertTrue(parse_args(['--heldout']).heldout)
        intervals = [(i * 5, i * 5 + 2) for i in range(len(HELDOUT_PHRASES))]
        segments = [SimpleNamespace(start=start, end=end, text=phrase)
                    for phrase, (start, end) in zip(HELDOUT_PHRASES, intervals)]
        result = evaluate(segments, intervals, 0.15, heldout=True)
        self.assertEqual(result['cer'], 0)
        self.assertTrue(result['equivalent_passed'])
        segments[0].text = '四加五等於八。七減三等於四。'
        self.assertFalse(evaluate(segments, intervals, 0.15, heldout=True)['equivalent_passed'])
        segments[0].text = HELDOUT_PHRASES[0]
        segments[2].text = segments[2].text.replace('磁場', '市場')
        self.assertFalse(evaluate(segments, intervals, 0.15, heldout=True)['equivalent_passed'])
        segments[2].text = HELDOUT_PHRASES[2]
        segments[0].end += 2
        segments[1].end += 2
        self.assertFalse(evaluate(segments, intervals, 0.15, heldout=True)['equivalent_passed'])
        with self.assertRaisesRegex(ValueError, 'one interval'):
            evaluate(segments, intervals[:-1], 0.15, heldout=True)
