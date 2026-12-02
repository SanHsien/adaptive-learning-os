"""Check complete Linux cgroup v2 exit during active synthetic browser OCR."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid

from posix_cgroup import _cgroup2_mount, _current_cgroup_path, _exec_worker, _populated


def run(engine, terminate):
    mount, root = _cgroup2_mount()
    scope = _current_cgroup_path(mount, root)
    if not scope.name.endswith(".scope"):
        raise RuntimeError("Run inside a dedicated delegated systemd scope")
    directory = scope / f"browser-ocr-{uuid.uuid4().hex}"
    directory.mkdir()
    child = None
    try:
        kill_file = directory / "cgroup.kill"
        if not kill_file.is_file():
            raise RuntimeError("cgroup.kill is required for scoped fallback cleanup")
        command = [
            sys.executable, "-u", str(Path(__file__).resolve().with_name("browser_ocr_close_smoke.py")),
            "--engine", engine,
        ]
        if terminate:
            command.append("--os-terminate")
        if os.geteuid() == 0:
            uid, gid = int(os.environ["SUDO_UID"]), int(os.environ["SUDO_GID"])
            command = ["/usr/bin/setpriv", "--reuid", str(uid), "--regid", str(gid), "--init-groups", *command]
        child = subprocess.Popen(
            [sys.executable, "-u", str(Path(__file__).resolve()), "--enter", str(directory), *command],
            start_new_session=True,
        )
        peak = 0
        deadline = time.monotonic() + 120
        while child.poll() is None:
            peak = max(peak, len((directory / "cgroup.procs").read_text().split()))
            if time.monotonic() >= deadline:
                raise TimeoutError("Browser OCR smoke exceeded 120 seconds")
            time.sleep(0.05)
        deadline = time.monotonic() + 5
        while _populated(directory) and time.monotonic() < deadline:
            time.sleep(0.05)
        populated = _populated(directory)
        print(json.dumps({
            "engine": engine, "os_termination": terminate, "child_exit": child.returncode,
            "peak_sampled_processes": peak, "populated_before_cleanup": int(populated),
        }), flush=True)
        if child.returncode != 0 or peak < 3 or populated:
            raise RuntimeError("Complete isolated browser cgroup exit was not observed")
    finally:
        if _populated(directory):
            (directory / "cgroup.kill").write_text("1", encoding="ascii")
            deadline = time.monotonic() + 10
            while _populated(directory) and time.monotonic() < deadline:
                time.sleep(0.05)
        if child is not None:
            child.wait(timeout=10)
        directory.rmdir()


if __name__ == "__main__":
    if len(sys.argv) > 3 and sys.argv[1] == "--enter":
        raise SystemExit(_exec_worker(sys.argv[2], sys.argv[3:]))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", required=True, choices=("chromium", "firefox", "webkit"))
    parser.add_argument("--os-terminate", action="store_true")
    args = parser.parse_args()
    run(args.engine, args.os_terminate)
