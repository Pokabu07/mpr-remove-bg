"""Windows DPAPI helpers for data protected to the current user account."""

from __future__ import annotations

import ctypes
import os
from ctypes import wintypes


class _DataBlob(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_ubyte)),
    ]


def _blob(data: bytes) -> tuple[_DataBlob, ctypes.Array]:
    buffer = ctypes.create_string_buffer(data)
    return _DataBlob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte))), buffer


def protect_for_current_user(data: bytes, description: str = "MPR Remove BG credential") -> bytes:
    return _crypt(data, description=description, protect=True)


def unprotect_for_current_user(data: bytes) -> bytes:
    return _crypt(data, description="", protect=False)


def _crypt(data: bytes, *, description: str, protect: bool) -> bytes:
    if os.name != "nt":
        raise OSError("Windows DPAPI is required to protect this data.")

    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    blob_type = ctypes.POINTER(_DataBlob)
    common_args = [
        blob_type,
        wintypes.LPCWSTR,
        blob_type,
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        blob_type,
    ]
    function = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    function.argtypes = common_args if protect else [
        blob_type,
        ctypes.POINTER(wintypes.LPWSTR),
        blob_type,
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        blob_type,
    ]
    function.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p

    source, source_buffer = _blob(data)
    result = _DataBlob()
    description_pointer = wintypes.LPWSTR()
    success = (
        function(
            ctypes.byref(source),
            description,
            None,
            None,
            None,
            0x1,
            ctypes.byref(result),
        )
        if protect
        else function(
            ctypes.byref(source),
            ctypes.byref(description_pointer),
            None,
            None,
            None,
            0x1,
            ctypes.byref(result),
        )
    )
    if not success:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(result.pbData, result.cbData)
    finally:
        kernel32.LocalFree(ctypes.cast(result.pbData, ctypes.c_void_p))
        if description_pointer:
            kernel32.LocalFree(ctypes.cast(description_pointer, ctypes.c_void_p))
        del source_buffer
