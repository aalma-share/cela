"""Reads the activity back: its lines, and one record per request.

It never writes, and never keeps a file open, so it gets in nobody's way.
"""

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from base import files
from base.activity import AGENT, PAGE, ActivityError, day_of
from base.folders import Folders


@dataclass
class Record:
    """What the activity says of one request: its lines, in the order written."""

    id: str
    lines: list[dict[str, Any]] = field(default_factory=list)

    def line(self, step: str) -> dict[str, Any] | None:
        """Returns the last line of a step, or None when it was not taken."""
        return next((x for x in reversed(self.lines) if x["step"] == step), None)


def read_lines(data: bytes) -> list[dict[str, Any]]:
    """Returns the lines of a file that are whole; one cut by a crash is left out."""
    found = []
    for raw in data.split(b"\n"):
        try:
            line = json.loads(raw)
        except (ValueError, RecursionError):
            continue
        if isinstance(line, dict) and all(
            isinstance(line.get(name), str) for name in ("at", "id", "step")
        ):
            found.append(line)
    return found


def places(folders: Folders, folder: str, name: str) -> list[Path]:
    """Returns the two places where a day can be: the current one, and the history.

    In this order, since a day goes from one to the other and never back.
    """
    return [
        folders.logs / folder / name,
        folders.history / name[:7] / folder / name,
    ]


def find_record(folders: Folders, request_id: str) -> tuple[Record, str]:
    """Returns what the activity has of a request, and how its file's name ends.

    Raises:
        ActivityError: a file could not be read, so what already ran is not known.
    """
    found = Record(request_id)
    day = day_of(request_id)
    for ending in (AGENT, PAGE):
        for path in places(folders, "activity", day + ending):
            try:
                data = files.read(path)
            except FileNotFoundError:
                continue
            except OSError as exc:
                raise ActivityError(f"the activity cannot be read: {exc}") from None
            found.lines += [x for x in read_lines(data) if x["id"] == request_id]
        if found.lines:
            return found, ending
    return found, AGENT
