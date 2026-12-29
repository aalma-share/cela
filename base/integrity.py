"""Looks that the files of the version that runs are the ones that were published.

What the page says of Cela, and what its tests proved, is of those. This finds one that
was edited, damaged, added or lost. It does not stop whoever changes this file too: that
is the same account, in the same folder.
"""

import contextlib
import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from base import files, folders
from base.errors import CelaError
from base.folders import Folders

# What an install leaves in a version's folder as its last act: the
# fingerprint of its files.
INSTALLED = "installed"
# What install/package.py says of a version: its number, that
# fingerprint and its address.
_PUBLISHED = "published"
# What an install makes there, and is in no version.
_MADE_THERE = {".venv", INSTALLED, _PUBLISHED}
_EVERY = timedelta(hours=1)


class ChangedInstallError(CelaError):
    """The files of this version are not the ones that were published."""


def look(here: Folders, now: bool = False) -> datetime | None:
    """Looks at every file of this version, unless it did in the last hour.

    Args:
        here: the `cela` folder, which keeps when it was last well.
        now: to look whenever the last time was.

    Returns:
        When they were last looked at, or None when this code is not in the place of an
        install, as in the repository.

    Raises:
        ChangedInstallError: one is not as it was published, or cannot be read.
    """
    program = folders.PROGRAM
    # Not by anything that its files say: they are what is looked at.
    if program.parent.name != "program":
        return None
    said = str(published(program).get("files"))
    if not now and (last := _last(here, said)):
        return last
    try:
        why = None if _of_all(program) == said else "are not as they were published"
    except OSError as exc:
        why = f"cannot all be read ({exc.strerror or exc})"
    if why:
        # Else what is asked would go on until the hour of the last time is over.
        with contextlib.suppress(OSError):
            files.delete(here.looked)
        raise ChangedInstallError(
            f"the files of Cela {program.name} on this machine {why}, so it runs"
            " nothing. The owner puts them right with the install line of Cela's"
            " README, and the connections, the passwords and the activity stay"
        )
    at = datetime.now(UTC)
    # One that is not kept only means that the next time looks again.
    with contextlib.suppress(OSError):
        files.write_again(here.looked, f"{said} {at.isoformat()}\n".encode("ascii"))
    return at


def published(program: Path) -> dict[str, Any]:
    """Returns what a version says of itself, or nothing when it was not published."""
    try:
        found = json.loads(files.read(program / _PUBLISHED, 4096))
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def _last(here: Folders, said: str) -> datetime | None:
    """Returns when these same files were last well, if it was in the last hour."""
    try:
        of, at = files.read(here.looked, 256).decode("ascii").split()
        last = datetime.fromisoformat(at)
        is_recent = timedelta(0) <= datetime.now(UTC) - last < _EVERY
    except (OSError, ValueError, TypeError):
        return None
    return last if of == said and is_recent else None


def _of_all(program: Path) -> str:
    """Returns one fingerprint of every file, as install/package.py makes it.

    Raises:
        OSError: one cannot be read.
    """
    found = {}
    for top in program.iterdir():
        if top.name in _MADE_THERE:
            continue
        for path in top.rglob("*") if top.is_dir() else [top]:
            inside = path.relative_to(program)
            # What is behind a link is not gone through, so one is never taken for well.
            is_file = path.is_symlink() or not path.is_dir()
            if "__pycache__" not in inside.parts and is_file:
                digest = hashlib.sha256(files.read(path)).hexdigest()
                found[inside.as_posix()] = digest
    each = "".join(f"{digest} {path}\n" for path, digest in sorted(found.items()))
    return hashlib.sha256(each.encode("utf-8")).hexdigest()
