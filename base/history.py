"""Moves the activity and the answers of more than 30 days to `logs/history/`.

By whole files and by the day the request came. Nothing is deleted nor copied: a file is
in one place or in the other, whenever this is cut.
"""

import contextlib
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

from base import files
from base.folders import Folders

KEPT_DAYS = 30
# An activity file begins with its day, and a folder of answers is named by it.
_DAY = re.compile(r"([0-9]{4}-[0-9]{2})-[0-9]{2}(?:(?:\.page)?\.jsonl)?")


def move_what_is_old(folders: Folders, now: datetime | None = None) -> None:
    """Moves each day that is old. One that cannot be moved stays for another time."""
    today = now or datetime.now(UTC)
    last = f"{today - timedelta(days=KEPT_DAYS):%Y-%m-%d}"
    for folder in (folders.activity, folders.answers):
        for path in _days(folder):
            month = _DAY.fullmatch(path.name)
            if month is None or path.name[:10] >= last:
                continue
            to = folders.history / month[1] / folder.name / path.name
            # Windows does not move what is open, and nothing is put over what is there.
            with contextlib.suppress(OSError):
                files.move_away(path, to)


def _days(folder: Path) -> list[Path]:
    try:
        return sorted(folder.iterdir())
    except OSError:
        return []
