"""Exercise real browser OCR during bounded Linux cgroup v2 memory pressure."""
import argparse
import json
import mmap
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

from posix_cgroup import _cgroup2_mount, _current_cgroup_path, _exec_worker, _populated


MIB = 1024 * 1024
MEMORY_MAX = 1536 * MIB
ANONYMOUS_PRESSURE = 160 * MIB
FILE_PRESSURE = 192 * MIB
PRESSURE_TIMEOUT = 30
PROCESS_TIMEOUT = 120


def _read_values(path):
    values = {}
    for line in path.read_text(encoding="ascii").splitlines():
        key, value = line.split()[:2]
        values[key] = int(value)
    return values


def _pgsteal(stat):
    if "pgsteal" in stat:
        return stat["pgsteal"]
    return stat.get("pgsteal_kswapd", 0) + stat.get("pgsteal_direct", 0)


def _pressure_total(path):
    for line in path.read_text(encoding="ascii").splitlines():
        fields = line.split()
        if fields and fields[0] == "some":
            return int(next(field.split("=", 1)[1] for field in fields[1:] if field.startswith("total=")))
    raise OSError("memory.pressure did not report some total")


def _snapshot(directory):
    stat = _read_values(directory / "memory.stat")
    events = _read_values(directory / "memory.events")
    return {
        "current": int((directory / "memory.current").read_text(encoding="ascii")),
        "high_events": events.get("high", 0),
        "pgsteal": _pgsteal(stat),
        "pressure_some_total": _pressure_total(directory / "memory.pressure"),
        "file_bytes": stat.get("file", 0),
    }


def _touch(path):
    Path(path).write_text("1", encoding="ascii")


def _wait_for_file(path, process, timeout, description):
    deadline = time.monotonic() + timeout
    while not Path(path).exists():
        if process.poll() is not None:
            raise RuntimeError(f"{description} exited early with code {process.returncode}")
        if time.monotonic() >= deadline:
            raise TimeoutError(f"Timed out waiting for {description}")
        time.sleep(0.05)


def _launch_in_cgroup(directory, command, *, stdout=subprocess.DEVNULL):
    if os.geteuid() == 0:
        uid = os.environ.get("SUDO_UID")
        gid = os.environ.get("SUDO_GID")
        if not uid or not gid:
            raise RuntimeError("Root execution requires SUDO_UID and SUDO_GID to launch the browser unprivileged")
        command = ["/usr/bin/setpriv", "--reuid", uid, "--regid", gid, "--init-groups", *command]
    return subprocess.Popen(
        [sys.executable, "-u", str(Path(__file__).resolve()), "--enter", str(directory), *command],
        stdout=stdout,
        stderr=subprocess.STDOUT if stdout == subprocess.PIPE else subprocess.DEVNULL,
        text=stdout == subprocess.PIPE,
        start_new_session=True,
    )


def _pressure_worker(temp_dir, release_file):
    temp_dir = Path(temp_dir)
    cache_file = temp_dir / "pressure.bin"
    anonymous = mmap.mmap(-1, ANONYMOUS_PRESSURE)
    try:
        for offset in range(0, ANONYMOUS_PRESSURE, 4096):
            anonymous[offset] = 1
        with cache_file.open("wb", buffering=0) as stream:
            chunk = b"p" * MIB
            for _ in range(FILE_PRESSURE // MIB):
                stream.write(chunk)
            os.fsync(stream.fileno())
        ready = temp_dir / "pressure-ready.tmp"
        ready.write_text(json.dumps({
            "anonymous_bytes": ANONYMOUS_PRESSURE,
            "file_bytes": FILE_PRESSURE,
        }), encoding="ascii")
        ready.replace(temp_dir / "pressure-ready.json")
        deadline = time.monotonic() + PROCESS_TIMEOUT
        while not Path(release_file).exists():
            if time.monotonic() >= deadline:
                raise TimeoutError("Timed out waiting for pressure release")
            time.sleep(0.05)
    finally:
        anonymous.close()
        cache_file.unlink(missing_ok=True)
    return 0


def _collect_process(process, timeout, label):
    try:
        output, _ = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        process.kill()
        output, _ = process.communicate(timeout=10)
        raise TimeoutError(f"{label} exceeded {timeout} seconds\n{output[-4000:]}")
    if process.returncode != 0:
        raise RuntimeError(f"{label} exited with code {process.returncode}\n{output[-4000:]}")
    records = []
    for line in output.splitlines():
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    if not any(record.get("result") == "PASS" for record in records):
        raise RuntimeError(f"{label} did not report OCR PASS\n{output[-4000:]}")
    if not any(record.get("phase") == "browser_closed" for record in records):
        raise RuntimeError(f"{label} did not report browser closure\n{output[-4000:]}")
    return records


def run(engine="chromium"):
    if not sys.platform.startswith("linux"):
        raise RuntimeError("cgroup v2 memory pressure smoke requires Linux")
    mount, root = _cgroup2_mount()
    scope = _current_cgroup_path(mount, root)
    if not scope.name.endswith(".scope"):
        raise RuntimeError("Run inside a dedicated delegated systemd scope")

    directory = scope / f"browser-ocr-memory-{uuid.uuid4().hex}"
    temp_dir = Path(tempfile.mkdtemp(prefix="adaptive-ocr-pressure-"))
    ready_file = temp_dir / "ocr-ready"
    continue_file = temp_dir / "ocr-continue"
    release_file = temp_dir / "pressure-release"
    ocr_process = None
    pressure_process = None
    peak_current = 0
    pressure_report = None
    before = None
    after = None
    supervisor = scope / f"supervisor-{uuid.uuid4().hex}"
    try:
        if os.geteuid() == 0:
            os.chown(temp_dir, int(os.environ['SUDO_UID']), int(os.environ['SUDO_GID']))
        supervisor.mkdir()
        (supervisor / "cgroup.procs").write_text(str(os.getpid()), encoding="ascii")
        (scope / "cgroup.subtree_control").write_text("+memory", encoding="ascii")
        directory.mkdir(mode=0o700)
        required = ("memory.current", "memory.high", "memory.max", "memory.events",
                    "memory.stat", "memory.pressure", "cgroup.events", "cgroup.procs", "cgroup.kill")
        missing = [name for name in required if not (directory / name).exists()]
        if missing:
            raise OSError(f"Required cgroup v2 memory files unavailable: {', '.join(missing)}")
        (directory / "memory.max").write_text(str(MEMORY_MAX), encoding="ascii")
        (directory / "memory.oom.group").write_text("1", encoding="ascii")

        resource_script = Path(__file__).resolve().with_name("browser_ocr_resource_smoke.py")
        ocr_command = [sys.executable, "-u", str(resource_script), "--engine", engine,
                       "--cycles", "3", "--summary-only", "--ready-file", str(ready_file),
                       "--continue-file", str(continue_file)]
        ocr_process = _launch_in_cgroup(directory, ocr_command, stdout=subprocess.PIPE)
        _wait_for_file(ready_file, ocr_process, PROCESS_TIMEOUT, "OCR pressure gate")
        before = _snapshot(directory)
        memory_high = before["current"] + 96 * MIB
        if memory_high >= MEMORY_MAX - 128 * MIB:
            raise RuntimeError("Insufficient headroom for bounded pressure")
        (directory / "memory.high").write_text(str(memory_high), encoding="ascii")
        peak_current = before["current"]

        pressure_command = [sys.executable, "-u", str(Path(__file__).resolve()),
                            "--pressure", str(temp_dir), str(release_file)]
        pressure_process = _launch_in_cgroup(directory, pressure_command)
        _wait_for_file(temp_dir / "pressure-ready.json", pressure_process,
                       PRESSURE_TIMEOUT, "bounded memory pressure worker")
        pressure_report = json.loads((temp_dir / "pressure-ready.json").read_text(encoding="ascii"))

        deadline = time.monotonic() + PRESSURE_TIMEOUT
        after = _snapshot(directory)
        while (after["high_events"] <= before["high_events"]
               or after["pgsteal"] <= before["pgsteal"]) and time.monotonic() < deadline:
            peak_current = max(peak_current, after["current"])
            time.sleep(0.05)
            after = _snapshot(directory)

        peak_current = max(peak_current, after["current"])
        high_delta = after["high_events"] - before["high_events"]
        reclaim_delta = after["pgsteal"] - before["pgsteal"]
        if high_delta <= 0 or reclaim_delta <= 0:
            raise RuntimeError(
                "Linux cgroup v2 pressure evidence incomplete "
                f"(memory.high events +{high_delta}, pgsteal +{reclaim_delta}, "
                f"peak {peak_current}, high {memory_high})"
            )

        _touch(continue_file)
        _wait_for_file(str(ready_file) + '.done', ocr_process, PROCESS_TIMEOUT,
                       "OCR success and cancellation under pressure")
        if pressure_process.poll() is not None:
            raise RuntimeError("Pressure worker exited before the pressured OCR cycle finished")
        pressure_sample = _snapshot(directory)
        _touch(release_file)
        pressure_process.wait(timeout=15)
        if pressure_process.returncode != 0:
            raise RuntimeError(f"Memory pressure worker exited with code {pressure_process.returncode}")
        pressure_process = None
        (directory / "memory.high").write_text("max", encoding="ascii")
        after = _snapshot(directory)
        _touch(str(continue_file) + '.released')
        recovery_records = _collect_process(ocr_process, PROCESS_TIMEOUT, "Same-browser OCR recovery")
        ocr_process = None
        if not any(record.get("cycles") == 3 and record.get("result") == "PASS" for record in recovery_records):
            raise RuntimeError("Three OCR cycles were not completed")
        if _populated(directory):
            raise RuntimeError("Browser or pressure worker remains in the scoped cgroup")

        result = {
            "result": "PASS",
            "engine": engine,
            "memory_high_bytes": memory_high,
            "memory_max_bytes": MEMORY_MAX,
            "memory_current_before_pressure": before["current"],
            "memory_current_peak_sampled": max(peak_current, pressure_sample["current"]),
            "memory_current_after_release": after["current"],
            "memory_high_events_delta": after["high_events"] - before["high_events"],
            "memory_stat_pgsteal_delta": after["pgsteal"] - before["pgsteal"],
            "memory_pressure_some_total_delta_usec": after["pressure_some_total"] - before["pressure_some_total"],
            "file_cache_before_pressure": before["file_bytes"],
            "file_pressure_bytes": pressure_report["file_bytes"],
            "anonymous_pressure_bytes": pressure_report["anonymous_bytes"],
            "ocr_under_pressure": "PASS",
            "same_browser_recovery": True,
            "ocr_after_release": "PASS",
            "pressure_worker_released": True,
            "cgroup_populated_after_cleanup": 0,
        }
        directory.rmdir()
        if directory.exists():
            raise RuntimeError("Scoped cgroup directory was not removed")
    finally:
        _touch(continue_file)
        _touch(release_file)
        _touch(str(continue_file) + ".released")
        for process in (ocr_process, pressure_process):
            if process is not None and process.poll() is None:
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    (directory / "cgroup.kill").write_text("1", encoding="ascii")
                    process.wait(timeout=10)
        if directory.exists():
            if _populated(directory):
                (directory / "cgroup.kill").write_text("1", encoding="ascii")
                deadline = time.monotonic() + 10
                while _populated(directory) and time.monotonic() < deadline:
                    time.sleep(0.05)
            if not _populated(directory):
                directory.rmdir()
        shutil.rmtree(temp_dir)
        # The scope is dedicated to this command. systemd removes the supervisor
        # subgroup when this process exits; moving back would violate no-internal-process.
    print(json.dumps(result), flush=True)


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--enter":
        raise SystemExit(_exec_worker(sys.argv[2], sys.argv[3:]))
    if len(sys.argv) == 4 and sys.argv[1] == "--pressure":
        raise SystemExit(_pressure_worker(sys.argv[2], sys.argv[3]))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", choices=("chromium", "firefox", "webkit"), default="chromium")
    run(parser.parse_args().engine)
