"""
Windows-only file operations that behave as their POSIX counterparts.

On Windows, a file opened in the usual way can't be replaced or deleted until
it's closed, and replacing a file that is open fails. The helpers here open
files so that they can be replaced while open, and replace a file even if it's
open, as os.rename() does on POSIX.
"""

import ctypes
import msvcrt
import os
from ctypes import wintypes

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

CreateFileW = kernel32.CreateFileW
CreateFileW.restype = wintypes.HANDLE
CreateFileW.argtypes = [
    wintypes.LPCWSTR,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.LPVOID,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.HANDLE,
]
SetFileInformationByHandle = kernel32.SetFileInformationByHandle
SetFileInformationByHandle.restype = wintypes.BOOL
SetFileInformationByHandle.argtypes = [
    wintypes.HANDLE,
    ctypes.c_int,
    wintypes.LPVOID,
    wintypes.DWORD,
]
CloseHandle = kernel32.CloseHandle
CloseHandle.restype = wintypes.BOOL
CloseHandle.argtypes = [wintypes.HANDLE]

INVALID_HANDLE_VALUE = wintypes.HANDLE(-1).value
GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
DELETE = 0x00010000
FILE_SHARE_READ = 0x1
FILE_SHARE_WRITE = 0x2
FILE_SHARE_DELETE = 0x4
OPEN_EXISTING = 3
FILE_ATTRIBUTE_NORMAL = 0x80
FILE_RENAME_INFO_EX = 22
FILE_RENAME_FLAG_REPLACE_IF_EXISTS = 0x1
FILE_RENAME_FLAG_POSIX_SEMANTICS = 0x2
ERROR_INVALID_FUNCTION = 1
ERROR_NOT_SUPPORTED = 50
ERROR_INVALID_PARAMETER = 87


def _open_handle(path, access):
    handle = CreateFileW(
        os.fspath(path),
        access,
        FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
        None,
        OPEN_EXISTING,
        FILE_ATTRIBUTE_NORMAL,
        None,
    )
    if handle == INVALID_HANDLE_VALUE:
        raise ctypes.WinError(ctypes.get_last_error())
    return handle


def shared_opener(path, flags):
    """
    An opener for open() that lets an existing file be replaced or deleted
    while it's open.
    """
    access = GENERIC_READ
    if flags & (os.O_WRONLY | os.O_RDWR):
        access |= GENERIC_WRITE
    return msvcrt.open_osfhandle(_open_handle(path, access), flags)


def replace(src, dst):
    """
    Rename src to dst, replacing dst if it exists, even if dst is open.

    Raise NotImplementedError if the Windows version or the filesystem
    doesn't support renaming with POSIX semantics.
    """
    dst = os.path.abspath(dst)

    class FILE_RENAME_INFO(ctypes.Structure):
        _fields_ = [
            ("Flags", wintypes.DWORD),
            ("RootDirectory", wintypes.HANDLE),
            ("FileNameLength", wintypes.DWORD),
            ("FileName", ctypes.c_wchar * (len(dst) + 1)),
        ]

    info = FILE_RENAME_INFO(
        FILE_RENAME_FLAG_REPLACE_IF_EXISTS | FILE_RENAME_FLAG_POSIX_SEMANTICS,
        None,
        len(dst) * ctypes.sizeof(ctypes.c_wchar),
        dst,
    )
    handle = _open_handle(src, DELETE)
    try:
        if not SetFileInformationByHandle(
            handle, FILE_RENAME_INFO_EX, ctypes.byref(info), ctypes.sizeof(info)
        ):
            error = ctypes.get_last_error()
            if error in {
                ERROR_INVALID_FUNCTION,
                ERROR_NOT_SUPPORTED,
                ERROR_INVALID_PARAMETER,
            }:
                raise NotImplementedError
            raise ctypes.WinError(error)
    finally:
        CloseHandle(handle)
