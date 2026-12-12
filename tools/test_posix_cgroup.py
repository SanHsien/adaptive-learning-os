"""Real Linux cgroup v2 integration tests using synthetic worker processes."""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from posix_cgroup import PosixCgroupJob


LINUX_CGROUP_AVAILABLE = sys.platform.startswith("linux") and bool(
    os.environ.get("ADAPTIVE_TRANSCRIBE_CGROUP")
)


def process_is_alive(pid):
    stat_path = Path(f"/proc/{pid}/stat")
    try:
        stat = stat_path.read_text(encoding="ascii")
    except FileNotFoundError:
        return False
    state = stat[stat.rfind(")") + 2:].split()[0]
    return state != "Z"


def wait_for(predicate, timeout=10):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return predicate()


@unittest.skipUnless(LINUX_CGROUP_AVAILABLE, "requires delegated Linux cgroup v2 test subtree")
class PosixCgroupIntegrationTests(unittest.TestCase):
    def test_memory_limit_is_enforced_by_kernel(self):
        job = PosixCgroupJob.create(memory_bytes=64 * 1024**2, active_processes=8, cpu_seconds=10)
        process = None
        try:
            process = job.launch([sys.executable, "-c", "data = bytearray(256 * 1024**2)"])
            process.wait(timeout=10)
            self.assertNotEqual(process.returncode, 0, "worker exceeded memory.max without being terminated")
        finally:
            job.close()
            if process is not None and process.poll() is None:
                process.kill()
                process.wait(timeout=5)

    def test_process_limit_is_enforced_by_kernel(self):
        job = PosixCgroupJob.create(memory_bytes=256 * 1024**2, active_processes=2, cpu_seconds=10)
        program = (
            "import subprocess,sys\n"
            "child=subprocess.Popen([sys.executable,'-c','import time;time.sleep(30)'])\n"
            "try:\n"
            " subprocess.Popen([sys.executable,'-c','pass'])\n"
            "except OSError:\n"
            " child.terminate(); child.wait(); raise SystemExit(42)\n"
            "raise SystemExit(43)"
        )
        process = None
        try:
            process = job.launch([sys.executable, "-c", program])
            process.wait(timeout=10)
            self.assertEqual(process.returncode, 42, "pids.max did not reject the extra process")
        finally:
            job.close()
            if process is not None and process.poll() is None:
                process.kill()
                process.wait(timeout=5)

    def test_cumulative_cpu_budget_terminates_worker(self):
        job = PosixCgroupJob.create(memory_bytes=256 * 1024**2, active_processes=8, cpu_seconds=0.5)
        process = None
        try:
            process = job.launch([sys.executable, "-c", "while True: pass"])
            process.wait(timeout=8)
            job.close()
            self.assertTrue(job.cpu_limit_exceeded, "CPU budget watchdog did not report its limit")
            self.assertNotEqual(process.returncode, 0)
        finally:
            if process is not None and process.poll() is None:
                process.kill()
                process.wait(timeout=5)
            job.close()

    def test_setsid_descendant_remains_in_cgroup_and_is_killed(self):
        with tempfile.TemporaryDirectory() as scratch:
            marker = Path(scratch) / "descendant.pid"
            child = (
                "import os,pathlib,sys,time; os.setsid(); "
                "marker=pathlib.Path(sys.argv[1]); pending=marker.with_suffix('.tmp'); "
                "pending.write_text(str(os.getpid()),encoding='ascii'); "
                "pending.replace(marker); time.sleep(30)"
            )
            parent = (
                "import pathlib,subprocess,sys; "
                "subprocess.Popen([sys.executable,'-c',sys.argv[1],sys.argv[2]])"
            )
            job = PosixCgroupJob.create()
            process = None
            descendant_pid = None
            try:
                process = job.launch([sys.executable, "-c", parent, child, str(marker)])
                process.wait(timeout=10)
                self.assertTrue(wait_for(marker.exists), "setsid descendant did not start")
                descendant_pid = int(marker.read_text(encoding="ascii"))
                self.assertTrue(process_is_alive(descendant_pid))
                job.close()
                self.assertFalse(wait_for(lambda: process_is_alive(descendant_pid)),
                                 "setsid descendant escaped cgroup cleanup")
            finally:
                job.close()
                if process is not None and process.poll() is None:
                    process.kill()
                    process.wait(timeout=5)

    def test_watchdog_cleans_descendants_after_host_exit(self):
        with tempfile.TemporaryDirectory() as scratch:
            marker = Path(scratch) / "descendant.pid"
            child = (
                "import os,pathlib,sys,time; os.setsid(); "
                "marker=pathlib.Path(sys.argv[1]); pending=marker.with_suffix('.tmp'); "
                "pending.write_text(str(os.getpid()),encoding='ascii'); "
                "pending.replace(marker); time.sleep(30)"
            )
            worker = (
                "import subprocess,sys,time; "
                "subprocess.Popen([sys.executable,'-c',sys.argv[1],sys.argv[2]]); time.sleep(30)"
            )
            host = (
                "import json,subprocess,sys,time; from posix_cgroup import PosixCgroupJob; "
                "job=PosixCgroupJob.create(); "
                "process=job.launch([sys.executable,'-c',sys.argv[1],sys.argv[2],sys.argv[3]]); "
                "print(json.dumps([str(job.directory),process.pid]),flush=True); time.sleep(30)"
            )
            environment = os.environ.copy()
            host_process = subprocess.Popen(
                [sys.executable, "-c", host, worker, child, str(marker)],
                cwd=Path(__file__).resolve().parent,
                env=environment,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
            )
            directory = None
            descendant_pid = None
            try:
                directory, _ = json.loads(host_process.stdout.readline())
                self.assertTrue(wait_for(marker.exists), "setsid descendant did not start")
                descendant_pid = int(marker.read_text(encoding="ascii"))
                self.assertTrue(process_is_alive(descendant_pid))
                host_process.kill()
                host_process.wait(timeout=5)
                self.assertTrue(wait_for(lambda: not Path(directory).exists()),
                                "independent watchdog did not remove the worker cgroup")
                self.assertFalse(process_is_alive(descendant_pid),
                                 "descendant survived abrupt host termination")
            finally:
                if host_process.poll() is None:
                    host_process.kill()
                    host_process.wait(timeout=5)
                host_process.stdout.close()
                if directory and Path(directory).exists():
                    kill_file = Path(directory) / "cgroup.kill"
                    if kill_file.exists():
                        kill_file.write_text("1", encoding="ascii")


if __name__ == "__main__":
    unittest.main()
