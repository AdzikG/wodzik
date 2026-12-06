"""Encryption of the user's data files with Windows DPAPI, and their safe writing.

The key belongs to the Windows account: another user, or someone reading the disk
from outside, cannot open the files. A program running as the same user still can -
DPAPI does not, and cannot, protect against that.
"""
import ctypes
import os
from ctypes import wintypes
from pathlib import Path

MAGIC = b"QEY1"  # prefix of protected data; anything else is taken as plain text from an older version


class _BLOB(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]


def _crypt(function_name: str, data: bytes) -> bytes | None:
    try:
        crypt32, kernel32 = ctypes.WinDLL("crypt32"), ctypes.WinDLL("kernel32")
    except (OSError, AttributeError):
        return None  # not Windows
    buffer = ctypes.create_string_buffer(data, len(data))
    source = _BLOB(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
    result = _BLOB()
    function = getattr(crypt32, function_name)
    if not function(ctypes.byref(source), None, None, None, None, 0, ctypes.byref(result)):
        return None
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        kernel32.LocalFree.argtypes = (ctypes.c_void_p,)
        kernel32.LocalFree(ctypes.cast(result.data, ctypes.c_void_p))


def protect(data: bytes) -> bytes:
    """Encrypted form of `data`; the data itself if encryption is unavailable."""
    sealed = _crypt("CryptProtectData", data)
    return MAGIC + sealed if sealed is not None else data


def write_atomic(path, data: bytes) -> None:
    """Replace the file at `path` with `data` so that a crash or a power cut leaves either the old
    file or the new one, never a half-written or empty one: a temporary file, flushed to the disk,
    then renamed over it. Raises OSError."""
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def unprotect(data: bytes) -> bytes | None:
    """The original bytes; None if the data was protected by another account or is damaged."""
    if not data.startswith(MAGIC):
        return data
    return _crypt("CryptUnprotectData", data[len(MAGIC):])
