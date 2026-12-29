"""Writing a file whole, and reading one without following a link.

A file that must never be read half-written is written to a new file beside it and moved
into place. Nothing else in Cela does it any other way.
"""

import contextlib
import os
import shutil
import stat
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

from base.errors import CelaError

# Where the system has them: an open that never follows a link, and one that never waits
# for the other end of a pipe.
_READ = (
    os.O_RDONLY
    | getattr(os, "O_NOFOLLOW", 0)
    | getattr(os, "O_NONBLOCK", 0)
    | getattr(os, "O_BINARY", 0)
)
# On Windows a file another program has open, such as an antivirus, cannot be moved nor
# replaced for an instant.
_MOVE_TRIES = 20
_MOVE_WAIT_SECONDS = 0.1


class ChangedError(CelaError):
    """The file is not as it was when it was read, so it was left as it is."""


def private_folder(folder: Path) -> None:
    """Makes a folder and each missing one above it, for the owner's account only.

    Raises:
        OSError: one could not be made.
    """
    missing = []
    for candidate in (folder, *folder.parents):
        if candidate.is_dir():
            break
        missing.append(candidate)
    # Each on its own: mkdir(parents=True) gives those above the last the default mode.
    for candidate in reversed(missing):
        candidate.mkdir(mode=0o700, exist_ok=True)


def read(path: Path, limit: int | None = None) -> bytes:
    """Reads a regular file, never through a link.

    Args:
        path: the file.
        limit: the most bytes it may have.

    Raises:
        FileNotFoundError: nothing is there.
        OSError: it is a link, is not a regular file, is larger than the limit, or
            cannot be read.
    """
    if path.is_symlink():
        raise OSError(f"{path} is a link")
    with open(os.open(path, _READ), "rb") as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise OSError(f"{path} is not a regular file")
        if limit is not None and info.st_size > limit:
            raise OSError(f"{path} is over {limit} bytes")
        return handle.read()


def write_new(path: Path, data: bytes) -> None:
    """Writes a new file whole, for the owner's account only, and only if none is there.

    Raises:
        FileExistsError: a file is already there. It is left as it is.
        OSError: it could not be written.
    """
    private_folder(path.parent)
    temporary = _beside(path, data)
    try:
        if sys.platform == "win32":
            _move(os.rename, temporary, path)
        else:
            # Unlike a rename, which on POSIX replaces what is there.
            os.link(temporary, path)
    finally:
        _discard(temporary)
    sync_folder(path.parent)


def write_over(path: Path, data: bytes, read_before: bytes | None) -> None:
    """Writes a file whole in place of the one that was read, if it has not changed.

    Args:
        path: the file.
        data: what it will hold.
        read_before: what it held when it was read, or None when it was not there.

    Raises:
        ChangedError: it holds something else by now.
        OSError: it could not be written.
    """
    try:
        if read_before is None:
            write_new(path, data)
            return
        if read(path) != read_before:
            raise ChangedError(
                f"{path} changed since it was read, so it was left as it is"
            )
    except (FileExistsError, FileNotFoundError):
        raise ChangedError(
            f"{path} changed since it was read, so it was left as it is"
        ) from None
    write_again(path, data)


def write_again(path: Path, data: bytes) -> None:
    """Writes a file whole in place of whatever was there.

    Raises:
        OSError: it could not be written.
    """
    private_folder(path.parent)
    temporary = _beside(path, data)
    try:
        _move(os.replace, temporary, path)
    finally:
        _discard(temporary)
    sync_folder(path.parent)


def move_away(path: Path, to: Path) -> None:
    """Moves a file or a whole folder to another place of the same disk.

    Raises:
        FileExistsError: something is there already. Both are left as they are.
        OSError: it could not be moved, as when Windows has it open.
    """
    if to.exists():
        raise FileExistsError(f"{to} is there already")
    private_folder(to.parent)
    _move(os.rename, path, to)
    sync_folder(to.parent)
    sync_folder(path.parent)


def delete(path: Path) -> None:
    """Deletes a file, if it is there.

    Raises:
        OSError: it could not be deleted, as when Windows has it open.
    """
    _move(lambda it, _: it.unlink(missing_ok=True), path, path)


def _beside(path: Path, data: bytes) -> Path:
    """Writes the data, down to the disk, in a new file of the same folder."""
    # mkstemp gives it mode 600.
    handle, name = tempfile.mkstemp(prefix=".", suffix=".tmp", dir=path.parent)
    try:
        with open(handle, "wb") as written:
            written.write(data)
            written.flush()
            os.fsync(written.fileno())
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise
    return Path(name)


def _move(move: Callable[[Path, Path], None], temporary: Path, path: Path) -> None:
    for left in reversed(range(_MOVE_TRIES)):
        try:
            move(temporary, path)
            return
        except PermissionError:
            if sys.platform != "win32" or not left:
                raise
            time.sleep(_MOVE_WAIT_SECONDS)


def _discard(temporary: Path) -> None:
    """Deletes what was not moved. One that is left harms nothing."""
    with contextlib.suppress(OSError):
        temporary.unlink()


def remove_folder(folder: Path) -> None:
    """Deletes a folder and all in it, if it is there.

    Raises:
        OSError: something in it could not be deleted.
    """

    def writable(function: Callable[[str], object], path: str, exc: Exception) -> None:
        # Windows does not delete a read-only file, which some programs leave.
        # Two commands may delete the same folder at once.
        if isinstance(exc, FileNotFoundError):
            return
        if function is not os.unlink:
            raise exc
        with contextlib.suppress(FileNotFoundError):
            os.chmod(path, stat.S_IWRITE)
            os.unlink(path)

    shutil.rmtree(folder, onexc=writable)


def sync_folder(folder: Path) -> None:
    """Makes a new name outlive a power cut. Windows has no such call."""
    if sys.platform == "win32":
        return
    handle = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(handle)
    finally:
        os.close(handle)
