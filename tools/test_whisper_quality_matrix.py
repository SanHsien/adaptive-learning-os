import unittest
from types import SimpleNamespace

from real_whisper_quality_matrix import PHRASES, edit_distance, equivalent, evaluate


class QualityMatrixTests(unittest.TestCase):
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
