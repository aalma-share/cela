"""Writes the activity: one JSON line per step of a request, before the step is taken.

Every line of a request is in the file of the day its id begins with, in UTC, as its
answer is. The requests of the agent go in one file and what the page does in another.
Several may write at once, each line under a lock.
"""

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from base import files
from base.errors import CelaError
from base.folders import Folders
from base.lock import HeldError, hold
from base.request import id_time

STEPS = ("received", "started", "ended")

# How the name of each one's file ends, after its day.
AGENT = ".jsonl"
PAGE = ".page.jsonl"
# How long a line waits for those that others write.
_WAIT_SECONDS = 10


class ActivityError(CelaError):
    """A step could not be written down or read. Nothing may run after this."""


def day_of(request_id: str) -> str:
    """Returns the day an id begins with, which names its activity and answers.

    Raises:
        ActivityError: it is not an id.
    """
    asked = id_time(request_id)
    if asked is None:
        raise ActivityError("a step is of a request with no id")
    return f"{asked:%Y-%m-%d}"


def answer_file(folders: Folders, request_id: str) -> Path:
    """Returns where the answer to a request is written."""
    return folders.answers / day_of(request_id) / f"{request_id}.json"


class Activity:
    """The activity of this machine, as the command or the page writes it."""

    def __init__(self, folders: Folders, ending: str = AGENT) -> None:
        self.folder = folders.activity
        self.lock = folders.activity_lock
        self.ending = ending

    def write(self, step: str, request_id: str, **fields: Any) -> None:
        """Writes one step down, on the disk, before the caller takes it.

        Args:
            step: one of STEPS.
            request_id: the request's id.
            **fields: what the step has besides; one that is None is left out.

        Raises:
            ActivityError: it could not be written.
        """
        if step not in STEPS:
            raise ActivityError(f"{step!r} is not a step")
        path = self.folder / f"{day_of(request_id)}{self.ending}"
        line = {"at": datetime.now(UTC).isoformat(), "id": request_id, "step": step}
        line |= {name: value for name, value in fields.items() if value is not None}
        try:
            data = json.dumps(line, allow_nan=False).encode("ascii") + b"\n"
            with hold(self.lock, "others are writing it", _WAIT_SECONDS):
                _append(path, data)
        except (OSError, HeldError, TypeError, ValueError) as exc:
            raise ActivityError(
                f"the activity could not be written: {getattr(exc, 'strerror', exc)}"
            ) from None


def _append(path: Path, data: bytes) -> None:
    files.private_folder(path.parent)
    new = not path.exists()
    with open(path, "a+b", opener=_private) as handle:
        # A line cut by a power failure stays alone: this one does not join it.
        if handle.seek(0, os.SEEK_END):
            handle.seek(-1, os.SEEK_END)
            if handle.read(1) != b"\n":
                data = b"\n" + data
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    if new:
        files.sync_folder(path.parent)


def _private(path: str, flags: int) -> int:
    return os.open(path, flags, 0o600)
