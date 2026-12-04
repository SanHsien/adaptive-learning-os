import json
import os
import sys
from types import SimpleNamespace
import subprocess
import unittest
from unittest.mock import patch

from real_whisper_resource_smoke import (
    gpu_memory_sample, try_gpu_memory_sample, retain_process_handles,
    wait_for_process_exits, close_process_handles, validate_timeline,
)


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

    @patch('real_whisper_resource_smoke.gpu_memory_sample')
    def test_transient_counter_failure_and_recovery(self, sample):
        row = dict(DedicatedUsage=100, SharedUsage=20, TotalCommitted=120)
        sample.side_effect = [subprocess.TimeoutExpired('powershell', 15),
                              subprocess.CalledProcessError(1, 'powershell'), None, row]
        self.assertEqual(try_gpu_memory_sample([123]), (None, True))
        self.assertEqual(try_gpu_memory_sample([123]), (None, True))
        self.assertEqual(try_gpu_memory_sample([123]), (None, False))
        self.assertEqual(try_gpu_memory_sample([123]), (row, False))

class ProcessExitTests(unittest.TestCase):
    def test_retained_handles_and_timeout(self):
        from unittest.mock import Mock

        api = SimpleNamespace(OpenProcess=Mock(side_effect=[101, 102]),
                              WaitForSingleObject=Mock(side_effect=[0, 258]),
                              WAIT_OBJECT_0=0, CloseHandle=Mock())
        with patch.dict(sys.modules, {'_winapi': api}):
            handles = {}
            retain_process_handles([1, 2, 1], handles)
            self.assertEqual(handles, {1: 101, 2: 102})
            self.assertEqual(api.OpenProcess.call_count, 2)
            with self.assertRaisesRegex(RuntimeError, 'process 2 did not exit'):
                wait_for_process_exits(handles)
            close_process_handles(handles)
            self.assertEqual(api.CloseHandle.call_count, 2)

    @unittest.skipUnless(os.name == 'nt', 'Windows process handles required')
    def test_real_process_exit(self):
        process = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])
        handles = {}
        try:
            retain_process_handles([process.pid], handles)
            self.assertIn(process.pid, handles)
            process.terminate()
            process.wait(timeout=5)
            wait_for_process_exits(handles)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)
            close_process_handles(handles)


class TimelineValidationTests(unittest.TestCase):
    def test_cue_crossing_inference_boundary_covers_both_windows(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as directory:
            target = Path(directory) / 'transcript.srt'
            target.write_text(
                '1\n00:01:59,900 --> 00:02:00,100\nfirst\n\n'
                '2\n00:03:59,000 --> 00:04:00,000\nlast\n',
                encoding='utf-8',
            )
            self.assertEqual(validate_timeline(target, 240), (2, 240.0))

    def test_missing_inference_window_is_reported(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as directory:
            target = Path(directory) / 'transcript.srt'
            target.write_text(
                '1\n00:00:00,000 --> 00:00:10,000\nfirst\n\n'
                '2\n00:04:00,000 --> 00:06:00,000\nlast\n',
                encoding='utf-8',
            )
            with self.assertRaisesRegex(AssertionError, r'Missing speech.*\[1\]'):
                validate_timeline(target, 360)

if __name__ == '__main__':
    unittest.main()
