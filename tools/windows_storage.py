"""Windows private directory creation using native security descriptors."""

import ctypes as c
import os
import hashlib
from contextlib import contextmanager
import stat
from ctypes import wintypes as w


kernel = c.WinDLL('kernel32', use_last_error=True)
security = c.WinDLL('advapi32', use_last_error=True)
kernel.GetCurrentProcess.restype = w.HANDLE
kernel.CloseHandle.argtypes = [w.HANDLE]
kernel.LocalFree.argtypes = [c.c_void_p]
kernel.LocalFree.restype = c.c_void_p
security.OpenProcessToken.argtypes = [w.HANDLE, w.DWORD, c.POINTER(w.HANDLE)]
security.GetTokenInformation.argtypes = [w.HANDLE, c.c_int, c.c_void_p, w.DWORD, c.POINTER(w.DWORD)]
security.ConvertSidToStringSidW.argtypes = [c.c_void_p, c.POINTER(w.LPWSTR)]
security.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [w.LPCWSTR, w.DWORD, c.POINTER(c.c_void_p), c.c_void_p]
security.GetNamedSecurityInfoW.argtypes = [w.LPWSTR, c.c_int, w.DWORD, c.POINTER(c.c_void_p), c.c_void_p, c.POINTER(c.c_void_p), c.c_void_p, c.POINTER(c.c_void_p)]
security.GetNamedSecurityInfoW.restype = w.DWORD
security.GetSecurityDescriptorControl.argtypes = [c.c_void_p, c.POINTER(w.WORD), c.POINTER(w.DWORD)]
security.GetAce.argtypes = [c.c_void_p, w.DWORD, c.POINTER(c.c_void_p)]


class SecurityAttributes(c.Structure):
    _fields_ = [('length', w.DWORD), ('descriptor', c.c_void_p), ('inherit', w.BOOL)]


class AclHeader(c.Structure):
    _fields_ = [('revision', c.c_ubyte), ('reserved', c.c_ubyte), ('size', w.WORD), ('count', w.WORD), ('reserved2', w.WORD)]


class AceHeader(c.Structure):
    _fields_ = [('type', c.c_ubyte), ('flags', c.c_ubyte), ('size', w.WORD), ('mask', w.DWORD)]


kernel.CreateDirectoryW.argtypes = [w.LPCWSTR, c.POINTER(SecurityAttributes)]


def checked(result):
    if not result:
        raise c.WinError(c.get_last_error())


def sid_string(sid):
    value = w.LPWSTR()
    checked(security.ConvertSidToStringSidW(sid, c.byref(value)))
    try:
        return value.value
    finally:
        kernel.LocalFree(c.cast(value, c.c_void_p))


def current_user_sid():
    token = w.HANDLE()
    checked(security.OpenProcessToken(kernel.GetCurrentProcess(), 8, c.byref(token)))
    try:
        size = w.DWORD()
        security.GetTokenInformation(token, 1, None, 0, c.byref(size))
        if not size.value:
            raise c.WinError(c.get_last_error())
        buffer = c.create_string_buffer(size.value)
        checked(security.GetTokenInformation(token, 1, buffer, size, c.byref(size)))
        return sid_string(c.cast(buffer, c.POINTER(c.c_void_p))[0])
    finally:
        kernel.CloseHandle(token)


def is_private_directory(path):
    return _is_private(path, directory=True)


def is_private_file(path):
    return _is_private(path, directory=False)


def _valid_type(info, directory):
    if info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        return False
    if directory:
        return stat.S_ISDIR(info.st_mode)
    return stat.S_ISREG(info.st_mode) and info.st_nlink == 1


def _is_private(path, *, directory):
    info = path.lstat()
    if not _valid_type(info, directory):
        return False
    user = current_user_sid()
    owner, acl, descriptor = c.c_void_p(), c.c_void_p(), c.c_void_p()
    status = security.GetNamedSecurityInfoW(str(path), 1, 5, c.byref(owner), None, c.byref(acl), None, c.byref(descriptor))
    if status:
        raise c.WinError(status)
    try:
        if not owner.value or not acl.value or sid_string(owner) != user:
            return False
        control, revision = w.WORD(), w.DWORD()
        checked(security.GetSecurityDescriptorControl(descriptor, c.byref(control), c.byref(revision)))
        required_control = 0x1004 if directory else 0x4
        if control.value & required_control != required_control:
            return False
        allowed = {user, 'S-1-5-18', 'S-1-5-32-544'}
        seen = set()
        for index in range(AclHeader.from_address(acl.value).count):
            ace = c.c_void_p()
            checked(security.GetAce(acl, index, c.byref(ace)))
            header = AceHeader.from_address(ace.value)
            expected_flags = 3 if directory else 0x10
            if header.type != 0 or header.flags != expected_flags or header.mask != 0x1f01ff:
                return False
            sid = sid_string(ace.value + c.sizeof(AceHeader))
            if sid not in allowed or sid in seen:
                return False
            seen.add(sid)
        after = path.lstat()
        return (seen == allowed and os.path.samestat(info, after)
                and _valid_type(after, directory))
    finally:
        kernel.LocalFree(descriptor)


def private_directory(path, *, exist_ok=True):
    user = current_user_sid()
    descriptor = c.c_void_p()
    principals = dict.fromkeys(('S-1-5-18', 'S-1-5-32-544', user))
    sddl = f'O:{user}D:P' + ''.join(f'(A;OICI;FA;;;{sid})' for sid in principals)
    checked(security.ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl, 1, c.byref(descriptor), None))
    try:
        attrs = SecurityAttributes(c.sizeof(SecurityAttributes), descriptor, False)
        if not kernel.CreateDirectoryW(str(path), c.byref(attrs)):
            error = c.get_last_error()
            if error != 183 or not exist_ok:
                raise c.WinError(error)
    finally:
        kernel.LocalFree(descriptor)
    if not is_private_directory(path):
        raise OSError(f'Unsafe transcription storage: {path}')


kernel.CreateMutexW.argtypes = [c.POINTER(SecurityAttributes), w.BOOL, w.LPCWSTR]
kernel.CreateMutexW.restype = w.HANDLE
kernel.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
kernel.WaitForSingleObject.restype = w.DWORD
kernel.ReleaseMutex.argtypes = [w.HANDLE]


@contextmanager
def storage_lock(root):
    """Serialize recovery across processes and Windows login sessions."""
    if not is_private_directory(root):
        raise OSError('Unsafe recovery root')
    info = root.lstat()
    user = current_user_sid()
    identity = hashlib.sha256(f'{user}:{info.st_dev}:{info.st_ino}'.encode()).hexdigest()
    name = 'Global\\AdaptiveLearningOS-' + identity
    descriptor = c.c_void_p()
    principals = dict.fromkeys(('S-1-5-18', 'S-1-5-32-544', user))
    sddl = f'O:{user}D:P' + ''.join(f'(A;;GA;;;{sid})' for sid in principals)
    checked(security.ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl, 1, c.byref(descriptor), None))
    try:
        attrs = SecurityAttributes(c.sizeof(SecurityAttributes), descriptor, False)
        handle = kernel.CreateMutexW(c.byref(attrs), False, name)
        checked(handle)
    finally:
        kernel.LocalFree(descriptor)
    acquired = False
    try:
        result = kernel.WaitForSingleObject(handle, 30000)
        if result == 258:
            raise TimeoutError('Windows recovery lock timed out')
        if result not in (0, 0x80):
            raise c.WinError(c.get_last_error())
        acquired = True
        if not os.path.samestat(info, root.lstat()) or not is_private_directory(root):
            raise OSError('Recovery root changed while acquiring lock')
        yield
    finally:
        try:
            if acquired:
                checked(kernel.ReleaseMutex(handle))
        finally:
            kernel.CloseHandle(handle)
