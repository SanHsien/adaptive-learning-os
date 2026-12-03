"""POSIX boot-scoped transcription storage and recovery."""

import os
import re
import shutil
import stat
import subprocess
import sys
import uuid
from pathlib import Path


JOB_NAME = re.compile(r'adaptive-transcribe-[a-zA-Z0-9_-]+\Z')


def ownership_record(folder, info):
    return f'{folder.name}:{info.st_ino}\n'.encode('ascii')


def windows_boot_id():
    """Read the kernel boot environment UUID; fail closed on unavailable data."""
    import ctypes
    from ctypes import wintypes

    query = ctypes.WinDLL('ntdll').NtQuerySystemInformation
    query.argtypes = [ctypes.c_int, ctypes.c_void_p, wintypes.ULONG,
                      ctypes.POINTER(wintypes.ULONG)]
    query.restype = ctypes.c_long
    buffer = ctypes.create_string_buffer(64)
    returned = wintypes.ULONG()
    status = query(90, buffer, len(buffer), ctypes.byref(returned))
    if status != 0 or not 16 <= returned.value <= len(buffer):
        raise OSError(f'Cannot read Windows boot identifier (NTSTATUS 0x{status & 0xffffffff:08x})')
    identity = uuid.UUID(bytes_le=buffer.raw[:16])
    if identity.int == 0:
        raise OSError('Windows boot identifier is empty')
    return str(identity)


def boot_id():
    if sys.platform == 'win32':
        return windows_boot_id()
    if sys.platform == 'darwin':
        value = subprocess.check_output(
            ['/usr/sbin/sysctl', '-n', 'kern.bootsessionuuid'],
            text=True, timeout=5).strip()
    else:
        value = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
    return str(uuid.UUID(value))


def private_directory(path):
    path.mkdir(mode=0o700, exist_ok=True)
    info = path.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
            or stat.S_IMODE(info.st_mode) != 0o700):
        raise OSError(f'Unsafe transcription storage: {path}')


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def prepare_storage(root, current_boot):
    """Return a private current-boot directory; recover known older boot jobs."""
    current_boot = str(uuid.UUID(current_boot))
    import fcntl

    private_directory(root)
    sync_directory(root.parent)
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        return recover_storage(root, current_boot)
    finally:
        os.close(fd)


def recover_storage(root, current_boot):
    current = root / current_boot
    private_directory(current)
    sync_directory(root)
    for previous in root.iterdir():
        try:
            if str(uuid.UUID(previous.name)) != previous.name or previous == current:
                continue
        except ValueError:
            continue
        info = previous.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
                or stat.S_IMODE(info.st_mode) != 0o700):
            continue
        for job in previous.iterdir():
            if not JOB_NAME.fullmatch(job.name):
                continue
            info = job.lstat()
            if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
                    or stat.S_IMODE(info.st_mode) != 0o700):
                continue
            marker = job / '.adaptive-owned'
            try:
                fd = os.open(marker, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            except OSError:
                continue
            with os.fdopen(fd, 'rb') as stream:
                marker_info = os.fstat(stream.fileno())
                if (not stat.S_ISREG(marker_info.st_mode) or marker_info.st_uid != os.getuid()
                        or stat.S_IMODE(marker_info.st_mode) != 0o600
                        or marker_info.st_nlink != 1
                        or stream.read(256) != ownership_record(job, info)):
                    continue
            if not os.path.samestat(info, job.lstat()):
                continue
            remove_registered_job(job)
        sync_directory(previous)
    return current


def remove_registered_job(job):
    """Remove material durably before removing the recovery marker."""
    job = Path(job)
    marker = job / '.adaptive-owned'
    for child in job.iterdir():
        if child == marker:
            continue
        if child.is_symlink() or not child.is_dir():
            child.unlink()
        else:
            shutil.rmtree(child)
    sync_directory(job)
    marker.unlink(missing_ok=True)
    job.rmdir()
    sync_directory(job.parent)


def register_job(folder):
    """Persist ownership before the caller writes any uploaded material."""
    folder = Path(folder)
    info = folder.lstat()
    if (not JOB_NAME.fullmatch(folder.name) or not stat.S_ISDIR(info.st_mode)
            or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700):
        raise OSError('Unsafe transcription job directory')
    fd = os.open(folder / '.adaptive-owned', os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'wb') as stream:
        stream.write(ownership_record(folder, info))
        stream.flush()
        os.fsync(stream.fileno())
    sync_directory(folder)
    sync_directory(folder.parent)
