"""The export file, optionally locked with a password, for moving the user's data to another computer.

DPAPI (protect.py) cannot be used here: its key belongs to this Windows account. The key is derived from
the password with scrypt, slow on purpose so that guessing a password by trying costs time, and the data
is encrypted with AES-256-GCM by Windows CNG (bcrypt.dll), which also detects a wrong password or a
changed file. The file stays JSON:

    {"wodzik": "zaszyfrowane", "v": 1, "kdf": "scrypt", "n": 131072, "r": 8, "p": 1,
     "salt": "<base64>", "nonce": "<base64>", "data": "<base64: ciphertext and tag>"}

The header is authenticated too (as additional data), so its parameters cannot be swapped unnoticed.
"""
import base64
import ctypes
import hashlib
import json
import os
import unicodedata
from ctypes import wintypes

MARK = "zaszyfrowane"   # the value of "wodzik" in a locked file
VERSION = 1
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2 ** 17, 8, 1   # OWASP's minimum for scrypt: 128 MiB, about half a second
MAX_SCRYPT_MEMORY = 256 * 1024 * 1024          # a file asking for more is refused (a crafted one could ask for GBs)
MIN_PASSWORD = 8
SALT_BYTES, NONCE_BYTES, TAG_BYTES, KEY_BYTES = 16, 12, 16, 32


class BadPassword(ValueError):
    """The password is wrong, or the file was changed or damaged: GCM cannot tell which."""


def is_locked(data) -> bool:
    return isinstance(data, dict) and data.get("wodzik") == MARK


def _key(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    # NFC: "ą" typed as one character or as a + combining ogonek is the same password
    secret = unicodedata.normalize("NFC", password).encode("utf-8")
    return hashlib.scrypt(secret, salt=salt, n=n, r=r, p=p, maxmem=MAX_SCRYPT_MEMORY + 1024 * 1024, dklen=KEY_BYTES)


def _header_bytes(header: dict) -> bytes:
    return json.dumps(header, sort_keys=True, separators=(",", ":")).encode("ascii")


def lock(data: dict, password: str) -> dict:
    """`data` locked with `password`, as the content of the export file. Takes about half a second:
    call it off the UI thread."""
    salt, nonce = os.urandom(SALT_BYTES), os.urandom(NONCE_BYTES)
    header = {"wodzik": MARK, "v": VERSION, "kdf": "scrypt", "n": SCRYPT_N, "r": SCRYPT_R, "p": SCRYPT_P,
              "salt": base64.b64encode(salt).decode("ascii"), "nonce": base64.b64encode(nonce).decode("ascii")}
    plain = json.dumps(data, ensure_ascii=False).encode("utf-8")
    sealed = _gcm(True, _key(password, salt, SCRYPT_N, SCRYPT_R, SCRYPT_P), nonce, _header_bytes(header), plain)
    return {**header, "data": base64.b64encode(sealed).decode("ascii")}


def unlock(locked: dict, password: str) -> dict:
    """The data of a locked file. Raises BadPassword, or ValueError for a file this version cannot read.
    Takes about half a second: call it off the UI thread."""
    header = {k: locked.get(k) for k in ("wodzik", "v", "kdf", "n", "r", "p", "salt", "nonce")}
    if header["v"] != VERSION or header["kdf"] != "scrypt":
        raise ValueError("plik jest z nowszej wersji Wodzika")
    n, r, p = header["n"], header["r"], header["p"]
    if not all(type(v) is int and v > 0 for v in (n, r, p)) or n & (n - 1) or n < 2 or p != 1 \
            or 128 * n * r > MAX_SCRYPT_MEMORY:
        raise ValueError("plik ma nieprawidłowe parametry szyfrowania")
    try:
        salt, nonce = base64.b64decode(header["salt"], validate=True), base64.b64decode(header["nonce"], validate=True)
        sealed = base64.b64decode(locked.get("data"), validate=True)
    except (TypeError, ValueError):
        raise ValueError("plik jest uszkodzony") from None
    if len(salt) < 8 or len(nonce) != NONCE_BYTES or len(sealed) < TAG_BYTES:
        raise ValueError("plik jest uszkodzony")
    plain = _gcm(False, _key(password, salt, n, r, p), nonce, _header_bytes(header), sealed)
    try:
        data = json.loads(plain.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise ValueError("plik jest uszkodzony") from None
    if not isinstance(data, dict):
        raise ValueError("to nie jest plik danych Wodzika")
    return data


# --- AES-GCM by Windows CNG -------------------------------------------------------------------------

STATUS_AUTH_TAG_MISMATCH = 0xC000A002


class _AuthInfo(ctypes.Structure):   # BCRYPT_AUTHENTICATED_CIPHER_MODE_INFO
    _fields_ = [("cbSize", wintypes.ULONG), ("dwInfoVersion", wintypes.ULONG),
                ("pbNonce", ctypes.c_void_p), ("cbNonce", wintypes.ULONG),
                ("pbAuthData", ctypes.c_void_p), ("cbAuthData", wintypes.ULONG),
                ("pbTag", ctypes.c_void_p), ("cbTag", wintypes.ULONG),
                ("pbMacContext", ctypes.c_void_p), ("cbMacContext", wintypes.ULONG),
                ("cbAAD", wintypes.ULONG), ("cbData", ctypes.c_ulonglong), ("dwFlags", wintypes.ULONG)]


def _bcrypt():
    lib = ctypes.WinDLL("bcrypt")
    handle = ctypes.POINTER(ctypes.c_void_p)
    for name, args in (
            ("BCryptOpenAlgorithmProvider", (handle, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.ULONG)),
            ("BCryptSetProperty", (ctypes.c_void_p, wintypes.LPCWSTR, ctypes.c_void_p, wintypes.ULONG, wintypes.ULONG)),
            ("BCryptGenerateSymmetricKey", (ctypes.c_void_p, handle, ctypes.c_void_p, wintypes.ULONG,
                                            ctypes.c_char_p, wintypes.ULONG, wintypes.ULONG)),
            ("BCryptEncrypt", (ctypes.c_void_p, ctypes.c_char_p, wintypes.ULONG, ctypes.c_void_p, ctypes.c_void_p,
                               wintypes.ULONG, ctypes.c_void_p, wintypes.ULONG, ctypes.POINTER(wintypes.ULONG),
                               wintypes.ULONG)),
            ("BCryptDecrypt", (ctypes.c_void_p, ctypes.c_char_p, wintypes.ULONG, ctypes.c_void_p, ctypes.c_void_p,
                               wintypes.ULONG, ctypes.c_void_p, wintypes.ULONG, ctypes.POINTER(wintypes.ULONG),
                               wintypes.ULONG)),
            ("BCryptDestroyKey", (ctypes.c_void_p,)),
            ("BCryptCloseAlgorithmProvider", (ctypes.c_void_p, wintypes.ULONG))):
        function = getattr(lib, name)
        function.argtypes, function.restype = args, ctypes.c_ulong   # NTSTATUS, compared unsigned
    return lib


def _gcm(encrypt: bool, key: bytes, nonce: bytes, aad: bytes, data: bytes) -> bytes:
    """Encrypt to ciphertext + tag, or decrypt ciphertext + tag (raises BadPassword on a wrong tag)."""
    lib = _bcrypt()

    def check(status: int, what: str) -> None:
        if status:
            raise OSError(f"{what}: 0x{status:08X}")

    algorithm, key_handle = ctypes.c_void_p(), ctypes.c_void_p()
    check(lib.BCryptOpenAlgorithmProvider(ctypes.byref(algorithm), "AES", None, 0), "BCryptOpenAlgorithmProvider")
    try:
        mode = ctypes.create_unicode_buffer("ChainingModeGCM")
        check(lib.BCryptSetProperty(algorithm, "ChainingMode", mode, ctypes.sizeof(mode), 0), "BCryptSetProperty")
        check(lib.BCryptGenerateSymmetricKey(algorithm, ctypes.byref(key_handle), None, 0, key, len(key), 0),
              "BCryptGenerateSymmetricKey")
        try:
            body = data if encrypt else data[:-TAG_BYTES]
            tag = ctypes.create_string_buffer(TAG_BYTES if encrypt else data[-TAG_BYTES:], TAG_BYTES)
            nonce_buffer = ctypes.create_string_buffer(nonce, len(nonce))
            aad_buffer = ctypes.create_string_buffer(aad, len(aad))
            info = _AuthInfo(cbSize=ctypes.sizeof(_AuthInfo), dwInfoVersion=1,
                             pbNonce=ctypes.addressof(nonce_buffer), cbNonce=len(nonce),
                             pbAuthData=ctypes.addressof(aad_buffer), cbAuthData=len(aad),
                             pbTag=ctypes.addressof(tag), cbTag=TAG_BYTES)
            out = ctypes.create_string_buffer(max(1, len(body)))
            done = wintypes.ULONG()
            function = lib.BCryptEncrypt if encrypt else lib.BCryptDecrypt
            status = function(key_handle, body, len(body), ctypes.byref(info), None, 0, out, len(body),
                              ctypes.byref(done), 0)
            if not encrypt and status == STATUS_AUTH_TAG_MISMATCH:
                raise BadPassword("złe hasło albo zmieniony plik")
            check(status, "BCryptEncrypt" if encrypt else "BCryptDecrypt")
            result = out.raw[:done.value]
            return result + tag.raw if encrypt else result
        finally:
            lib.BCryptDestroyKey(key_handle)
    finally:
        lib.BCryptCloseAlgorithmProvider(algorithm, 0)
