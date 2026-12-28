"""The passwords: kept by Windows Credential Manager, and by nothing of Cela's.

The owner types each one once, in a terminal of this machine. What needs it reads it
by itself, in the process that runs the request: it is in no argument, no environment
variable, no file and no line of the activity.
"""

import ctypes
import sys
from ctypes import wintypes

from base.errors import CelaError

# What Windows calls a credential of a program's own, kept on this machine alone.
_GENERIC = 1
_THIS_MACHINE = 2
_NOT_FOUND = 1168
# The most Windows takes, in bytes: two for each character.
_MAX_BYTES = 5 * 512


class PasswordError(CelaError):
    """A password could not be kept or read. It never says which."""


class _Credential(ctypes.Structure):
    """What Windows calls CREDENTIALW."""

    _fields_ = (
        ("Flags", wintypes.DWORD),
        ("Type", wintypes.DWORD),
        ("TargetName", wintypes.LPWSTR),
        ("Comment", wintypes.LPWSTR),
        ("LastWritten", wintypes.FILETIME),
        ("CredentialBlobSize", wintypes.DWORD),
        ("CredentialBlob", ctypes.POINTER(ctypes.c_char)),
        ("Persist", wintypes.DWORD),
        ("AttributeCount", wintypes.DWORD),
        ("Attributes", ctypes.c_void_p),
        ("TargetAlias", wintypes.LPWSTR),
        ("UserName", wintypes.LPWSTR),
    )


def kept(of: str) -> str | None:
    """Returns the password that is kept of a login, or None when there is none.

    Args:
        of: whose it is, as its type names it: the server and the user, never the
            connection's name, so that it is not given to another server.

    Raises:
        PasswordError: Windows did not say.
    """
    found = ctypes.POINTER(_Credential)()
    if not _windows().CredReadW(_name(of), _GENERIC, 0, ctypes.byref(found)):
        code = ctypes.get_last_error()
        if code == _NOT_FOUND:
            return None
        raise PasswordError(f"Windows did not give the password: error {code}")
    try:
        one = found.contents
        data = ctypes.string_at(one.CredentialBlob, one.CredentialBlobSize)
        return data.decode("utf-16-le")
    finally:
        _windows().CredFree(found)


def keep(of: str, user: str, password: str) -> None:
    """Keeps the password of a login, in the place of any that there was.

    Raises:
        PasswordError: it is too long, or Windows did not take it.
    """
    data = password.encode("utf-16-le")
    if len(data) > _MAX_BYTES:
        raise PasswordError("it is longer than Windows Credential Manager takes")
    one = _Credential(
        Type=_GENERIC,
        TargetName=_name(of),
        CredentialBlobSize=len(data),
        CredentialBlob=ctypes.cast(
            ctypes.create_string_buffer(data, len(data)), ctypes.POINTER(ctypes.c_char)
        ),
        Persist=_THIS_MACHINE,
        UserName=user,
    )
    if not _windows().CredWriteW(ctypes.byref(one), 0):
        code = ctypes.get_last_error()
        raise PasswordError(f"Windows did not keep the password: error {code}")


def _name(of: str) -> str:
    return f"cela:{of.lower()}"


def _windows() -> ctypes.CDLL:
    """Returns the library of Windows that keeps them.

    Raises:
        PasswordError: this is not Windows.
    """
    if sys.platform != "win32":
        raise PasswordError("only Windows Credential Manager keeps the passwords")
    library = ctypes.WinDLL("advapi32", use_last_error=True)
    library.CredReadW.argtypes = [
        *(wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD),
        ctypes.POINTER(ctypes.POINTER(_Credential)),
    ]
    library.CredReadW.restype = wintypes.BOOL
    library.CredWriteW.argtypes = [ctypes.POINTER(_Credential), wintypes.DWORD]
    library.CredWriteW.restype = wintypes.BOOL
    library.CredFree.argtypes = [ctypes.c_void_p]
    library.CredFree.restype = None
    return library
