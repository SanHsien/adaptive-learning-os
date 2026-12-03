"""Boot-scoped transcription storage and recovery."""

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


def private_directory(path, *, exist_ok=True):
    if sys.platform == 'win32':
        from windows_storage import private_directory as create_private
        return create_private(path, exist_ok=exist_ok)
    path.mkdir(mode=0o700, exist_ok=exist_ok)
    info = path.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
            or stat.S_IMODE(info.st_mode) != 0o700):
        raise OSError(f'Unsafe transcription storage: {path}')


def sync_directory(path):
    if sys.platform == 'win32':
        # Windows does not expose POSIX directory fsync through os.open.
        # File contents are flushed separately; power-loss durability is unproven.
        return
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def prepare_storage(root, current_boot):
    """Return a private current-boot directory; recover known older boot jobs."""
    current_boot = str(uuid.UUID(current_boot))
    if sys.platform == 'win32':
        from windows_storage import storage_lock
        private_directory(root)
        with storage_lock(root):
            return recover_storage(root, current_boot)
    import fcntl

    private_directory(root)
    sync_directory(root.parent)
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        return recover_storage(root, current_boot)
    finally:
        os.close(fd)


def is_private_job_directory(path, info):
    if sys.platform == 'win32':
        from windows_storage import is_private_directory
        return is_private_directory(path) and os.path.samestat(info, path.lstat())
    return (stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid()
            and stat.S_IMODE(info.st_mode) == 0o700)


def marker_matches(marker, job, info):
    try:
        if sys.platform == 'win32':
            from windows_storage import is_private_file
            if not is_private_file(marker):
                return False
            before = marker.lstat()
            flags = os.O_RDONLY | os.O_BINARY
        else:
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        with os.fdopen(os.open(marker, flags), 'rb') as stream:
            marker_info = os.fstat(stream.fileno())
            if sys.platform == 'win32':
                if (not os.path.samestat(before, marker_info)
                        or not os.path.samestat(before, marker.lstat())
                        or not is_private_file(marker)):
                    return False
            elif (not stat.S_ISREG(marker_info.st_mode) or marker_info.st_uid != os.getuid()
                  or stat.S_IMODE(marker_info.st_mode) != 0o600):
                return False
            return marker_info.st_nlink == 1 and stream.read(256) == ownership_record(job, info)
    except OSError:
        return False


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
        if not is_private_job_directory(previous, info):
            continue
        for job in previous.iterdir():
            if not JOB_NAME.fullmatch(job.name):
                continue
            info = job.lstat()
            if not is_private_job_directory(job, info):
                continue
            if not marker_matches(job / '.adaptive-owned', job, info):
                continue
            if not os.path.samestat(info, job.lstat()):
                continue
            remove_registered_job(job, identity=info)
        sync_directory(previous)
    return current


def remove_windows_child(child):
    """Remove a job entry without following nested Windows reparse points."""
    info = child.lstat()
    if info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        if info.st_reparse_tag == stat.IO_REPARSE_TAG_SYMLINK:
            child.unlink()
        elif info.st_reparse_tag == stat.IO_REPARSE_TAG_MOUNT_POINT:
            child.rmdir()
        else:
            raise OSError('Unrecognized reparse point in transcription job')
    elif stat.S_ISDIR(info.st_mode):
        for entry in child.iterdir():
            remove_windows_child(entry)
        child.rmdir()
    else:
        child.unlink()


def remove_registered_job(job, *, identity=None, registration_failed=False):
    """Remove material durably before removing the recovery marker."""
    job = Path(job)
    marker = job / '.adaptive-owned'
    info = job.lstat()
    if sys.platform == 'win32':
        from windows_storage import is_private_directory
        if (not JOB_NAME.fullmatch(job.name)
                or not is_private_directory(job.parent.parent)
                or not is_private_directory(job.parent)
                or not is_private_job_directory(job, info)
                or (identity is not None and not os.path.samestat(identity, info))
                or (not registration_failed and not marker_matches(marker, job, info))):
            raise OSError('Unsafe transcription job cleanup')
        if registration_failed:
            # No material is accepted before registration succeeds.
            if any(child != marker for child in job.iterdir()):
                raise OSError('Unexpected material in unregistered transcription job')
        if not os.path.samestat(info, job.lstat()):
            raise OSError('Transcription job changed before cleanup')
    for child in job.iterdir():
        if child == marker:
            continue
        if sys.platform == 'win32':
            remove_windows_child(child)
        elif child.is_symlink() or not child.is_dir():
            child.unlink()
        else:
            shutil.rmtree(child)
    sync_directory(job)
    restore_marker = not registration_failed and marker_matches(marker, job, info)
    marker.unlink(missing_ok=True)
    try:
        job.rmdir()
    except OSError:
        # Only re-register the original, still-private, empty directory.
        if (restore_marker and os.path.samestat(info, job.lstat())
                and is_private_job_directory(job, info) and not any(job.iterdir())):
            register_job(job)
        raise
    sync_directory(job.parent)


def register_job(folder):
    """Persist ownership before the caller writes any uploaded material."""
    folder = Path(folder)
    info = folder.lstat()
    if not JOB_NAME.fullmatch(folder.name) or not is_private_job_directory(folder, info):
        raise OSError('Unsafe transcription job directory')
    fd = os.open(folder / '.adaptive-owned', os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'wb') as stream:
        stream.write(ownership_record(folder, info))
        stream.flush()
        os.fsync(stream.fileno())
    if sys.platform == 'win32' and not marker_matches(folder / '.adaptive-owned', folder, info):
        raise OSError('Unsafe transcription ownership marker')
    sync_directory(folder)
    sync_directory(folder.parent)
