import json
import subprocess
import unittest
from unittest.mock import patch

from real_whisper_resource_smoke import gpu_memory_sample


class GpuMemoryTests(unittest.TestCase):
    @patch('real_whisper_resource_smoke.subprocess.run')
    def test_aggregate_multiple_gpu_rows(self, run):
        rows = [
            dict(DedicatedUsage=100, SharedUsage=20, TotalCommitted=120),
            dict(DedicatedUsage=300, SharedUsage=40, TotalCommitted=340),
        ]
        run.return_value = subprocess.CompletedProcess([], 0, json.dumps(rows), '')
        self.assertEqual(gpu_memory_sample([123, 456]), dict(
            DedicatedUsage=400, SharedUsage=60, TotalCommitted=460))
        self.assertIn('^pid_(123|456)_', run.call_args.args[0][-1])
        self.assertTrue(run.call_args.kwargs['check'])

    @patch('real_whisper_resource_smoke.subprocess.run')
    def test_single_row_and_no_rows(self, run):
        row = dict(DedicatedUsage=100, SharedUsage=20, TotalCommitted=120)
        run.return_value = subprocess.CompletedProcess([], 0, json.dumps(row), '')
        self.assertEqual(gpu_memory_sample([123]), row)
        for output in ('', '[]', 'null'):
            run.return_value = subprocess.CompletedProcess([], 0, output, '')
            self.assertIsNone(gpu_memory_sample([123]))

    @patch('real_whisper_resource_smoke.subprocess.run')
    def test_counter_failure_propagates(self, run):
        run.side_effect = subprocess.CalledProcessError(1, 'powershell')
        with self.assertRaises(subprocess.CalledProcessError):
            gpu_memory_sample([123])


if __name__ == '__main__':
    unittest.main()
