"""Puts a version of Cela in use, goes back to the one before, looks for a newer one.

Each version is a folder of `program/`, and `program/in-use` names the one the launcher
runs. It is the last thing that an install writes, so it never names one that is not
whole. `config/` and `logs/` are never touched from here.
"""

import contextlib
import json
import os
import re
import sys
import urllib.request
from collections.abc import Callable
from http.client import HTTPException
from pathlib import Path
from typing import Any

from base import VERSION, files, folders, launcher
from base.config import read_app, read_connections
from base.errors import CelaError
from base.folders import Folders
from base.lock import hold, is_held
from base.processes import StepError, run_told
from base.trust import trusted

# What an install leaves in a version's folder as its last act: the
# fingerprint of its files.
INSTALLED = "installed"
# What install/package.py says of a version: its number, that
# fingerprint and its address.
_PUBLISHED = "published"
_CHANGES = "CHANGES.md"
_LOOK_SECONDS = 20
_MAX_CHANGES = 256 * 1024
# An earlier version left there the 40 letters of its commit.
_WHOLE = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
_NUMBER = re.compile(r"(?:0|[1-9][0-9]{0,5})(?:\.(?:0|[1-9][0-9]{0,5})){2}")
_USE_SECONDS = 60
# One version puts another in use: so the command `use` and what is in `program/` cannot
# change.
# cmd goes on reading a file where it was, and an update may have changed it meanwhile:
# so what runs Cela and the end are one line. With no `call` the status would be lost.
_FOR_CMD = (
    "@echo off\r\n"
    "setlocal\r\n"
    'set /p CELA_VERSION=<"%~dp0in-use"\r\n'
    r'"%~dp0%CELA_VERSION%\.venv\Scripts\python.exe" -I -m base %*'
    " & call exit /b %%errorlevel%%\r\n"
)
# Git Bash runs this one, and not through cmd. It would turn what begins with `/`, such
# as the id of something in Azure, into a path of Windows: here only that of --file is.
_FOR_BASH = r"""#!/bin/sh
program=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
version=$(tr -d '\r\n' < "$program/in-use")
file=
for arg do
  shift
  if [ -n "$file" ] && [ "$arg" != - ]; then arg=$(cygpath -w -- "$arg"); fi
  case $arg in --file) file=1 ;; *) file= ;; esac
  set -- "$@" "$arg"
done
python="$program/$version/.venv/Scripts/python.exe"
CELA_ASKED_BY=$(cat "/proc/$PPID/winpid" 2>/dev/null)
export CELA_ASKED_BY
MSYS2_ARG_CONV_EXCL='*' exec "$python" -I -m base "$@"
"""

_NO_LAUNCHER = (
    "there is no cela.exe, or it does not run on this machine, so PowerShell uses"
    " cela.cmd: there, what has any of & | < > ^ % goes only in a file, and `cela ask`"
    " should not be allowed without a question"
)

Say = Callable[[str], None]


class UpdateError(CelaError):
    """A version could not be put in use."""


def use_of(folder: Path) -> list[str]:
    """Returns what puts a version already installed in use, by its own code."""
    inside = ("Scripts", "python.exe") if sys.platform == "win32" else ("bin", "python")
    return [str(folder.joinpath(".venv", *inside)), "-I", "-m", "base", "use"]


def put_in_use(say: Say) -> None:
    """Puts the version this code is in use. An install ends in it, and going back.

    Where it is says which `cela` folder it is of: nothing else is looked at.

    Raises:
        CelaError: it is not where an install leaves it, it cannot read the config, or
            a file could not be read or written.
    """
    own = folders.PROGRAM
    here = Folders(own.parent.parent)
    if own.parent != here.program or own.name != VERSION:
        raise UpdateError(
            f"this says it is Cela {VERSION}, and {own} is not where that one goes"
        )
    fingerprint = str(_published(own).get("files"))
    if not _WHOLE.fullmatch(fingerprint):
        raise UpdateError(f"{own} does not say the fingerprint of its files")
    # An earlier version ran all the time, and would go on by its own code.
    if is_held(here.logs / "worker.lock"):
        raise UpdateError(
            "the worker of the version before is running: close its window, and install"
            " again"
        )
    # Both are read before anything changes: what one of them names is not deleted.
    before, earlier = in_use(here), _number_in(here.program / "before")
    if before is not None and _order(before) < _order(VERSION):
        _check_config(here)
    _write(own / INSTALLED, f"{fingerprint}\n")
    _write(here.program / "cela.cmd", _FOR_CMD)
    _write(here.program / "cela", _FOR_BASH)
    if before not in (None, VERSION):
        _write(here.program / "before", f"{before}{os.linesep}")
    taken = None
    try:
        # With the one of before there, PowerShell would go on with that version. Until
        # there is another, `cela.cmd` is found.
        taken = _take_launcher(here)
        _write(here.program / "in-use", f"{VERSION}{os.linesep}")
    except UpdateError:
        launcher.give_back(here.program, taken)
        # The one in use is the same, so going back from it leads where it did.
        if earlier is not None:
            _write(here.program / "before", f"{earlier}{os.linesep}")
        raise
    if sys.platform == "win32" and not launcher.make(
        here.program, Path(use_of(own)[0])
    ):
        say(_NO_LAUNCHER)
    _drop_all_but(here, {VERSION, earlier if before in (None, VERSION) else before})
    say(f"Cela {VERSION} is in use")


def _check_config(here: Folders) -> None:
    """Refuses to take the place of a version when this one cannot read its config."""
    read_app(here)
    for file, why in read_connections(here).mistakes.items():
        raise UpdateError(f"it cannot read {file}: {why}")


def _drop_all_but(here: Folders, kept: set[str | None]) -> None:
    """Deletes the versions that are neither in use nor the one before."""
    for folder in here.program.iterdir():
        if _NUMBER.fullmatch(folder.name) and folder.name not in kept:
            with contextlib.suppress(OSError):
                files.remove_folder(folder)


def newer() -> dict[str, str] | None:
    """Asks where this version was published whether there is a newer one.

    Returns:
        Its number, what it brings and the line that installs it, or None when this one
        is the newest, or was not published.

    Raises:
        UpdateError: that place did not answer, or said nothing that is known.
    """
    address = _published(folders.PROGRAM).get("address")
    if address is None:
        return None
    try:
        with urllib.request.urlopen(
            f"{address}/{_CHANGES}", timeout=_LOOK_SECONDS, context=trusted()
        ) as answer:
            changes = answer.read(_MAX_CHANGES).decode("utf-8", "replace")
    except (OSError, ValueError, HTTPException) as exc:
        why = getattr(exc, "reason", None) or exc
        raise UpdateError(f"{address} did not answer: {why}") from None
    parts = re.split(r"(?m)^## (?=[0-9])", changes)[1:]
    above = [x for x in parts if _is_above(x.partition("\n")[0].strip())]
    if not parts:
        raise UpdateError(f"{address} does not say which versions there are")
    if not above:
        return None
    return {
        "version": above[0].partition("\n")[0].strip(),
        # The page shows it as plain text.
        "changes": "".join(above).replace("**", "").strip(),
        "line": f"irm {address}/install/get.ps1 | iex",
    }


def _is_above(number: str) -> bool:
    return bool(_NUMBER.fullmatch(number)) and _order(number) > _order(VERSION)


def _published(program: Path) -> dict[str, Any]:
    """Returns what a version says of itself, or nothing when it was not published."""
    try:
        found = json.loads(files.read(program / _PUBLISHED, 4096))
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def go_back(here: Folders, say: Say) -> None:
    """Puts the version before in use again, with nothing downloaded.

    A request that is running goes on with the version it began with.

    Raises:
        CelaError: there is none, or it could not be.
    """
    before = _number_in(here.program / "before")
    folder = here.program / str(before)
    if before in (None, in_use(here)) or not _is_whole(folder):
        raise UpdateError("there is no version before this one on this machine")
    told = (use_of(folder), folder, dict(os.environ), say, _USE_SECONDS)
    # An install holds it while it fills its folder, which this may delete.
    with hold(here.program / "installing", "an install of Cela is running"):
        # An earlier version would leave it there.
        if taken := _take_launcher(here):
            with contextlib.suppress(OSError):
                taken.unlink()
        try:
            run_told(*told)
        except StepError as exc:
            if sys.platform == "win32" and in_use(here) == VERSION:
                launcher.make(here.program, Path(use_of(folders.PROGRAM)[0]))
            raise UpdateError(str(exc)) from None
        if sys.platform == "win32" and not (here.program / "cela.exe").exists():
            say(_NO_LAUNCHER)


def _take_launcher(here: Folders) -> Path | None:
    try:
        return launcher.take(here.program)
    except OSError:
        raise UpdateError(
            "another program, such as an antivirus, has cela.exe open: nothing was"
            " changed. Try again in a moment"
        ) from None


def _is_whole(program: Path) -> bool:
    """Returns whether the install of a version came to its end."""
    try:
        data = files.read(program / INSTALLED, 1024)
    except OSError:
        return False
    return bool(_WHOLE.fullmatch(data.decode("ascii", "replace").strip()))


def in_use(here: Folders) -> str | None:
    """Returns the number of the version that the launcher runs.

    Raises:
        UpdateError: the file is there and cannot be read.
    """
    return _number_in(here.program / "in-use")


def _order(number: str) -> tuple[int, ...]:
    return tuple(map(int, number.split(".")))


def _number_in(path: Path) -> str | None:
    try:
        text = files.read(path, 1024).decode("ascii", "replace").strip()
    except FileNotFoundError:
        return None
    except OSError as exc:
        # Not the same as none: a program may have it open for an instant.
        raise UpdateError(f"{path} could not be read: {exc.strerror or exc}") from None
    return text if _NUMBER.fullmatch(text) else None


def _write(path: Path, text: str) -> None:
    """Writes a file whole, unless it already says that."""
    data = text.encode("ascii")
    try:
        with contextlib.suppress(FileNotFoundError):
            if files.read(path) == data:
                return
        files.write_again(path, data)
    except OSError as exc:
        raise UpdateError(
            f"{path} could not be written, so the version in use is the one there was:"
            f" {exc.strerror or exc}"
        ) from None
