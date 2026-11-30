"""Linux cgroup v2 lifecycle and resource limits for transcription workers."""

import os
import re
import select
import subprocess
import sys
import time
import uuid
from pathlib import Path


MEMORY_LIMIT_BYTES = 4 * 1024**3
PROCESS_LIMIT = 8
CPU_LIMIT_SECONDS = 14400
CPU_LIMIT_EXIT_CODE = 42
CPU_POLL_SECONDS = 0.1
CGROUP_CLEANUP_SECONDS = 10
REQUIRED_CONTROLLERS = {"cpu", "memory", "pids"}


def _unescape_mount_field(value):
    return re.sub(r"\\([0-7]{3})", lambda match: chr(int(match.group(1), 8)), value)


def _cgroup2_mount():
    for line in Path("/proc/self/mountinfo").read_text(encoding="utf-8").splitlines():
        before, separator, after = line.partition(" - ")
        if not separator or not after.startswith("cgroup2 "):
            continue
        fields = before.split()
        return Path(_unescape_mount_field(fields[4])).resolve(), _unescape_mount_field(fields[3])
    raise OSError("Linux cgroup v2 mount was not found")


def _current_cgroup_path(mountpoint, mount_root):
    for line in Path("/proc/self/cgroup").read_text(encoding="utf-8").splitlines():
        hierarchy, controllers, relative = line.split(":", 2)
        if hierarchy == "0" and not controllers:
            if relative == mount_root:
                return mountpoint
            prefix = mount_root.rstrip("/") + "/"
            if not relative.startswith(prefix):
                raise OSError("Current cgroup is outside the visible cgroup v2 mount root")
            return mountpoint / relative[len(prefix):]
    raise OSError("Current process cgroup v2 path was not found")


def _enable_controllers(directory):
    available_path = directory / "cgroup.controllers"
    enabled_path = directory / "cgroup.subtree_control"
    available = set(available_path.read_text(encoding="ascii").split())
    missing_available = REQUIRED_CONTROLLERS - available
    if missing_available:
        raise OSError(f"cgroup v2 controllers unavailable: {', '.join(sorted(missing_available))}")

    enabled = set(enabled_path.read_text(encoding="ascii").split())
    missing_enabled = REQUIRED_CONTROLLERS - enabled
    if missing_enabled:
        processes = (directory / "cgroup.procs").read_text(encoding="ascii").split()
        if processes:
            raise OSError("cgroup v2 delegation has processes and required controllers are not enabled")
        with enabled_path.open("w", encoding="ascii") as stream:
            stream.write(" ".join(f"+{name}" for name in sorted(missing_enabled)))
        enabled = set(enabled_path.read_text(encoding="ascii").split())
    if not REQUIRED_CONTROLLERS.issubset(enabled):
        raise OSError("cgroup v2 required controllers could not be enabled")


def _candidate_bases():
    mountpoint, mount_root = _cgroup2_mount()
    configured = os.environ.get("ADAPTIVE_TRANSCRIBE_CGROUP")
    if configured:
        candidate = Path(configured).resolve()
        if os.path.commonpath((str(mountpoint), str(candidate))) != str(mountpoint):
            raise OSError("ADAPTIVE_TRANSCRIBE_CGROUP must be inside the cgroup v2 mount")
        return [candidate]

    current = _current_cgroup_path(mountpoint, mount_root)
    candidates = []
    candidate = current
    while candidate == mountpoint or mountpoint in candidate.parents:
        candidates.append(candidate)
        if candidate == mountpoint:
            break
        candidate = candidate.parent
    return candidates


def _find_base():
    failures = []
    for candidate in _candidate_bases():
        try:
            _enable_controllers(candidate)
            return candidate
        except (OSError, PermissionError) as exc:
            failures.append(f"{candidate}: {exc}")
    detail = "; ".join(failures[-4:])
    raise OSError(f"No writable delegated cgroup v2 subtree with cpu, memory and pids controllers ({detail})")


def _populated(directory):
    for line in (directory / "cgroup.events").read_text(encoding="ascii").splitlines():
        key, value = line.split()
        if key == "populated":
            return value == "1"
    raise OSError("cgroup.events did not report populated state")


def _cpu_usage_usec(directory):
    for line in (directory / "cpu.stat").read_text(encoding="ascii").splitlines():
        key, value = line.split()
        if key == "usage_usec":
            return int(value)
    raise OSError("cpu.stat did not report usage_usec")


def _kill_and_remove(directory):
    if not directory.exists():
        return True
    kill_file = directory / "cgroup.kill"
    events_file = directory / "cgroup.events"
    if not kill_file.exists() or not events_file.exists():
        return False

    deadline = time.monotonic() + CGROUP_CLEANUP_SECONDS
    while time.monotonic() < deadline:
        try:
            kill_file.write_text("1", encoding="ascii")
            if not _populated(directory):
                directory.rmdir()
                return True
        except FileNotFoundError:
            return True
        except OSError:
            time.sleep(0.05)
            continue
        time.sleep(0.05)
    return False


class PosixCgroupJob:
    """A worker cgroup whose independent watchdog survives host-process exit."""

    def __init__(self, directory, cpu_seconds):
        self.directory = directory
        self.cpu_seconds = cpu_seconds
        self.watchdog = None
        self.cpu_limit_exceeded = False

    @classmethod
    def create(cls, *, memory_bytes=MEMORY_LIMIT_BYTES, active_processes=PROCESS_LIMIT,
               cpu_seconds=CPU_LIMIT_SECONDS):
        if not sys.platform.startswith("linux"):
            raise OSError("cgroup v2 worker isolation is available only on Linux")
        if memory_bytes <= 0 or active_processes < 1 or cpu_seconds <= 0:
            raise ValueError("cgroup resource limits must be positive")

        base = _find_base()
        directory = base / f"adaptive-transcribe-{os.getpid()}-{uuid.uuid4().hex}"
        directory.mkdir(mode=0o700)
        job = cls(directory, cpu_seconds)
        try:
            (directory / "memory.max").write_text(str(memory_bytes), encoding="ascii")
            (directory / "pids.max").write_text(str(active_processes), encoding="ascii")
            (directory / "cpu.max").write_text("max 100000", encoding="ascii")
            (directory / "memory.oom.group").write_text("1", encoding="ascii")
            swap_limit = directory / "memory.swap.max"
            if swap_limit.exists():
                swap_limit.write_text("0", encoding="ascii")
            if not (directory / "cgroup.kill").exists():
                raise OSError("cgroup v2 cgroup.kill is required for complete descendant cleanup")
            job._start_watchdog()
            return job
        except BaseException:
            watchdog = job.watchdog
            if watchdog is not None:
                try:
                    if watchdog.stdin and not watchdog.stdin.closed:
                        watchdog.stdin.close()
                    watchdog.wait(timeout=CGROUP_CLEANUP_SECONDS + 2)
                except subprocess.TimeoutExpired:
                    watchdog.kill()
                    watchdog.wait(timeout=5)
                finally:
                    if watchdog.stdout and not watchdog.stdout.closed:
                        watchdog.stdout.close()
            _kill_and_remove(directory)
            raise

    def _start_watchdog(self):
        script = str(Path(__file__).resolve())
        self.watchdog = subprocess.Popen(
            [sys._base_executable, "-I", script, "watch", str(self.directory), str(self.cpu_seconds)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            close_fds=True,
            start_new_session=True,
        )
        readable, _, _ = select.select([self.watchdog.stdout], [], [], 5)
        ready = self.watchdog.stdout.read(1) if readable else b""
        self.watchdog.stdout.close()
        if ready != b"1":
            raise OSError("cgroup cleanup watchdog did not initialize")

    def launch(self, command, *, stderr=subprocess.DEVNULL):
        if not command:
            raise ValueError("worker command cannot be empty")
        script = str(Path(__file__).resolve())
        bootstrap = [sys._base_executable, "-I", script, "exec", str(self.directory), "--", *command]
        # Linux pids.max counts threads as well as processes. Avoid nested native pools.
        environment = os.environ.copy()
        for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS", "BLIS_NUM_THREADS"):
            environment[name] = "1"
        return subprocess.Popen(
            bootstrap,
            env=environment,
            stdout=subprocess.DEVNULL,
            stderr=stderr,
            close_fds=True,
            start_new_session=True,
        )

    def close(self):
        if self.watchdog is None:
            if not _kill_and_remove(self.directory):
                raise OSError("cgroup worker cleanup was not confirmed")
            return

        if self.watchdog.stdin and not self.watchdog.stdin.closed:
            self.watchdog.stdin.close()
        try:
            returncode = self.watchdog.wait(timeout=CGROUP_CLEANUP_SECONDS + 2)
        except subprocess.TimeoutExpired:
            cleaned = _kill_and_remove(self.directory)
            self.watchdog.kill()
            self.watchdog.wait(timeout=5)
            if not cleaned:
                raise OSError("cgroup cleanup watchdog timed out and cleanup was not confirmed")
            return

        if returncode == CPU_LIMIT_EXIT_CODE:
            self.cpu_limit_exceeded = True
        elif returncode not in (0, 1):
            _kill_and_remove(self.directory)
            raise OSError("cgroup CPU accounting watchdog failed")
        if self.directory.exists() and not _kill_and_remove(self.directory):
            raise OSError("cgroup worker cleanup was not confirmed")


def _watch(directory, cpu_seconds):
    directory = Path(directory)
    if not (directory / "cgroup.kill").exists():
        return 1
    sys.stdout.write("1")
    sys.stdout.flush()
    input_fd = sys.stdin.fileno()
    cpu_limit_usec = int(cpu_seconds * 1_000_000)

    while True:
        readable, _, _ = select.select([input_fd], [], [], CPU_POLL_SECONDS)
        if readable:
            if os.read(input_fd, 1) == b"":
                return 0 if _kill_and_remove(directory) else 1
            return 1 if _kill_and_remove(directory) else 2
        try:
            if _cpu_usage_usec(directory) >= cpu_limit_usec:
                return CPU_LIMIT_EXIT_CODE if _kill_and_remove(directory) else 2
        except OSError:
            return 2


def _exec_worker(directory, command):
    if not command:
        return 2
    try:
        (Path(directory) / "cgroup.procs").write_text(str(os.getpid()), encoding="ascii")
    except OSError:
        return 126
    os.execvpe(command[0], command, os.environ)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        return 2
    mode = argv.pop(0)
    if mode == "watch" and len(argv) == 2:
        return _watch(argv[0], float(argv[1]))
    if mode == "exec" and len(argv) >= 3 and argv[1] == "--":
        return _exec_worker(argv[0], argv[2:])
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
