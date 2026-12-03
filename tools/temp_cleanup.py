"""Remove one server-owned transcription directory after its owner exits."""

import os
import shutil
import sys
import time
from pathlib import Path


def main():
    folder = Path(sys.argv[1])
    identity = folder.stat(follow_symlinks=False)
    registered = len(sys.argv) > 2 and sys.argv[2] == "registered"
    if registered:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from boot_cleanup import remove_registered_job
    # The parent keeps this pipe open until normal cleanup or process death.
    sys.stdout.buffer.write(b'1')
    sys.stdout.buffer.flush()
    sys.stdin.buffer.read()
    deadline = time.monotonic() + 30
    while True:
        try:
            current = folder.stat(follow_symlinks=False)
            if not os.path.samestat(identity, current):
                return 1
            if registered:
                remove_registered_job(folder, identity=identity)
            else:
                shutil.rmtree(folder)
            return 0
        except FileNotFoundError:
            if not folder.exists():
                return 0
        except OSError:
            pass
        if time.monotonic() >= deadline:
            return 1
        time.sleep(.1)


if __name__ == '__main__':
    sys.exit(main())
