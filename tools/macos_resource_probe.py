"""Bounded, diagnostic-only probes of native macOS worker containment."""

import ctypes
import mmap
import os
import resource
import subprocess
import sys
import threading


def sandbox_probe():
    lib = ctypes.CDLL('/usr/lib/libsandbox.dylib')
    lib.sandbox_init.argtypes = [ctypes.c_char_p, ctypes.c_uint64, ctypes.POINTER(ctypes.c_char_p)]
    lib.sandbox_init.restype = ctypes.c_int
    error = ctypes.c_char_p()
    result = lib.sandbox_init(b'(version 1) (allow default) (deny process-fork)', 0, ctypes.byref(error))
    print('SANDBOX_INIT', result, error.value, flush=True)
    if result:
        return
    for name, operation in (('setsid', os.setsid), ('setpgid', lambda: os.setpgid(0, 0))):
        try:
            operation()
            print('SELF_SESSION', name, 'ALLOWED', flush=True)
        except OSError as exc:
            print('SELF_SESSION', name, 'DENIED', exc.errno, flush=True)
    thread = threading.Thread(target=lambda: print('THREAD_OK', flush=True))
    thread.start()
    thread.join()
    for name, operation in (
        ('fork', os.fork),
        ('posix_spawn', lambda: os.posix_spawn('/usr/bin/true', ['true'], os.environ)),
    ):
        try:
            pid = operation()
            if pid == 0:
                os._exit(0)
            os.waitpid(pid, 0)
            print(name, 'ALLOWED', flush=True)
        except OSError as exc:
            print(name, 'DENIED', exc.errno, flush=True)


def memory_probe():
    print('RLIMIT_AS_INITIAL', resource.getrlimit(resource.RLIMIT_AS), flush=True)
    limit = 256 * 1024 * 1024
    try:
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
        print('RLIMIT_AS', resource.getrlimit(resource.RLIMIT_AS), flush=True)
        with mmap.mmap(-1, limit + 4096):
            print('OVERSIZE_MMAP_ALLOWED', flush=True)
    except (OSError, ValueError, MemoryError) as exc:
        print('MEMORY_PROBE_ERROR', repr(exc), flush=True)


def native_memory_probe():
    # Darwin rlim_t is uint64_t. Use libc directly in an isolated process.
    class Rlimit(ctypes.Structure):
        _fields_ = [('current', ctypes.c_uint64), ('maximum', ctypes.c_uint64)]

    libc = ctypes.CDLL('/usr/lib/libSystem.B.dylib', use_errno=True)
    libc.setrlimit.argtypes = [ctypes.c_int, ctypes.POINTER(Rlimit)]
    libc.setrlimit.restype = ctypes.c_int
    libc.getrlimit.argtypes = [ctypes.c_int, ctypes.POINTER(Rlimit)]
    libc.getrlimit.restype = ctypes.c_int
    limit = 256 * 1024 * 1024
    requested = Rlimit(limit, limit)
    result = libc.setrlimit(resource.RLIMIT_AS, ctypes.byref(requested))
    error = ctypes.get_errno() if result else 0
    print('NATIVE_RLIMIT_AS_SET', result, error, flush=True)
    if result:
        return
    observed = Rlimit()
    result = libc.getrlimit(resource.RLIMIT_AS, ctypes.byref(observed))
    print('NATIVE_RLIMIT_AS_GET', result, observed.current, observed.maximum, flush=True)
    if result or observed.current != limit or observed.maximum != limit:
        return
    try:
        with mmap.mmap(-1, limit + 4096):
            print('NATIVE_OVERSIZE_MMAP_ALLOWED', flush=True)
    except (OSError, ValueError, MemoryError) as exc:
        print('NATIVE_OVERSIZE_MMAP_DENIED', repr(exc), flush=True)


def data_limit_probe():
    # RLIMIT_DATA may restrict traditional heap allocation but not mmap.
    # Each allocation is bounded and confined to this diagnostic process.
    limit = 128 * 1024 * 1024
    print('RLIMIT_DATA_INITIAL', resource.getrlimit(resource.RLIMIT_DATA), flush=True)
    try:
        resource.setrlimit(resource.RLIMIT_DATA, (limit, limit))
    except (OSError, ValueError) as exc:
        print('RLIMIT_DATA_SET_ERROR', repr(exc), flush=True)
        return
    print('RLIMIT_DATA_OBSERVED', resource.getrlimit(resource.RLIMIT_DATA), flush=True)
    try:
        allocation = bytearray(limit + 4096)
        allocation[-1] = 1
        print('RLIMIT_DATA_OVERSIZE_HEAP_ALLOWED', flush=True)
        del allocation
    except (OSError, MemoryError) as exc:
        print('RLIMIT_DATA_OVERSIZE_HEAP_DENIED', repr(exc), flush=True)
    try:
        with mmap.mmap(-1, limit + 4096) as allocation:
            for offset in range(0, len(allocation), mmap.PAGESIZE):
                allocation[offset] = 1
            print('RLIMIT_DATA_OVERSIZE_MMAP_ALLOWED', flush=True)
    except (OSError, ValueError, MemoryError) as exc:
        print('RLIMIT_DATA_OVERSIZE_MMAP_DENIED', repr(exc), flush=True)


def footprint_probe():
    # Diagnostic only: the Mach task API is not a portable resource limit.
    # Probe this subprocess only, without privileges or external targets.
    lib = ctypes.CDLL('/usr/lib/libSystem.B.dylib')
    try:
        set_limit = lib.task_set_phys_footprint_limit
        task = ctypes.c_uint.in_dll(lib, 'mach_task_self_').value
    except (AttributeError, ValueError) as exc:
        print('FOOTPRINT_API_UNAVAILABLE', repr(exc), flush=True)
        return
    set_limit.argtypes = [ctypes.c_uint, ctypes.c_int, ctypes.POINTER(ctypes.c_int)]
    set_limit.restype = ctypes.c_int
    previous = ctypes.c_int(-1)
    limit_mib = 128
    result = set_limit(task, limit_mib, ctypes.byref(previous))
    print('FOOTPRINT_SET', result, 'PREVIOUS_MIB', previous.value, flush=True)
    if result != 0:
        return
    # Touch each page in a bounded anonymous mapping; an accepted setter
    # alone does not establish that the kernel enforces the requested limit.
    size = 192 * 1024 * 1024
    try:
        with mmap.mmap(-1, size) as allocation:
            for offset in range(0, size, mmap.PAGESIZE):
                allocation[offset] = 1
            print('FOOTPRINT_OVERSIZE_SURVIVED', size, flush=True)
    except (OSError, MemoryError, ValueError) as exc:
        print('FOOTPRINT_ALLOCATION_ERROR', repr(exc), flush=True)


def cpu_probe():
    resource.setrlimit(resource.RLIMIT_CPU, (1, 2))
    print('RLIMIT_CPU', resource.getrlimit(resource.RLIMIT_CPU), flush=True)
    while True:
        pass


if __name__ == '__main__':
    if sys.platform != 'darwin':
        raise SystemExit('macOS only')
    probes = {'sandbox': sandbox_probe, 'memory': memory_probe, 'native-memory': native_memory_probe, 'data-limit': data_limit_probe, 'footprint': footprint_probe, 'cpu': cpu_probe}
    if len(sys.argv) == 2:
        probes[sys.argv[1]]()
    else:
        for name in probes:
            try:
                result = subprocess.run([sys.executable, __file__, name], timeout=8, check=False)
                print('PROBE_EXIT', name, result.returncode, flush=True)
            except subprocess.TimeoutExpired:
                print('PROBE_TIMEOUT', name, flush=True)
