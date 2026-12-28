"""A lock of the system on a file, which lets go by itself when its process dies."""

import os
import sys
import threading
import time
from pathlib import Path
from typing import BinaryIO

from base import files
from base.errors import CelaError

_WAIT_SECONDS = 0.02
_LOOKING = threading.Lock()


class HeldError(CelaError):
    """Another process holds the lock."""


def hold(path: Path, held: str, seconds: float = 0) -> BinaryIO:
    """Takes a lock, and holds it while the returned file stays open.

    Args:
        path: the lock's file, made if it is not there.
        held: what to say when another process has it.
        seconds: how long to wait for it.

    Raises:
        HeldError: another process still has it.
        OSError: the file could not be opened.
    """
    files.private_folder(path.parent)
    ends = time.monotonic() + seconds
    handle = open(path, "a+b", opener=_private)  # noqa: SIM115
    while True:
        try:
            _take(handle)
            return handle
        except OSError:
            if time.monotonic() >= ends:
                handle.close()
                raise HeldError(held) from None
            time.sleep(_WAIT_SECONDS)
        except BaseException:
            handle.close()
            raise


def is_held(path: Path) -> bool:
    """Whether a process holds a lock now. It takes it for an instant to know."""
    try:
        handle = open(path, "r+b")  # noqa: SIM115
    except OSError:
        return False
    # One look at a time: two at once would each take the other's for a holder.
    with _LOOKING, handle:
        try:
            _take(handle)
        except OSError:
            return True
        _let_go(handle)
    return False


def _private(path: str, flags: int) -> int:
    return os.open(path, flags, 0o600)


if sys.platform == "win32":
    import msvcrt

    def _take(handle: BinaryIO) -> None:
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)

    def _let_go(handle: BinaryIO) -> None:
        # Closing it does too, but Windows does not say when.
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
else:
    import fcntl

    def _take(handle: BinaryIO) -> None:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def _let_go(handle: BinaryIO) -> None:
        fcntl.flock(handle, fcntl.LOCK_UN)
