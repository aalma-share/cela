"""The requests that run now: each has a folder in `temp/run/`, with a lock.

Whoever runs one holds its lock for as long as it lives, so one whose lock is free was
cut. It is ended here, once, from what is on the disk, by whoever comes after.
"""

import contextlib
import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from base import files
from base.activity import Activity, answer_file
from base.activity_reader import Record, find_record
from base.errors import CelaError
from base.folders import Folders
from base.lock import HeldError, hold, is_held
from base.processes import stop_group
from base.request import Answer, UnreadableError, id_time, read_answer

# One that is being made has its folder and not its lock, for an instant.
_YOUNG = timedelta(minutes=1)
# What its lock may take, since a page looks at each one by taking it.
_LOCK_SECONDS = 5
# How long the end of what others left may take, with all of them. The rest is for
# another time.
_SETTLE_SECONDS = 10
_LOOK_SECONDS = 0.05
# An open page takes each lock for an instant, and a change must not be missed by it.
_CHANGE_SECONDS = 0.5
_MAY_BE = "may have been applied"


@dataclass(frozen=True)
class Run:
    """The folder of one request while it runs."""

    folder: Path

    @property
    def id(self) -> str:
        return self.folder.name

    @property
    def lock(self) -> Path:
        """Held by who asked, until the request has its ending."""
        return self.folder / "lock"

    @property
    def process_lock(self) -> Path:
        """Held by the process apart, while it is there."""
        return self.folder / "process.lock"

    @property
    def number(self) -> Path:
        """The number of the process apart."""
        return self.folder / "process"

    @property
    def told(self) -> Path:
        """There when the folder only stays because it could not be deleted."""
        return self.folder / "told"

    @property
    def files(self) -> Path:
        """Where the process apart works, and leaves what its library does."""
        return self.folder / "files"


@dataclass(frozen=True)
class Cut:
    """One request that was cut, once it has its ending."""

    id: str
    connection: str | None
    outcome: str

    def __str__(self) -> str:
        of = f", on {self.connection}," if self.connection else ""
        return f"{self.id}{of} was cut or stopped. It ended: {self.outcome}"


@contextlib.contextmanager
def running(folders: Folders, request_id: str) -> Iterator[Run]:
    """Gives a request its folder, and holds its lock until it has its ending.

    One that is cut, by whatever is raised, leaves its folder for who comes after.

    Raises:
        CelaError: the folder could not be made.
    """
    run = Run(folders.running / request_id)
    try:
        lock = hold(run.lock, f"{run.folder} is in use", _LOCK_SECONDS)
        files.private_folder(run.files)
    except OSError as exc:
        raise CelaError(f"{run.folder} cannot be used: {exc.strerror}") from None
    with lock:
        yield run
        # Looked at while nobody else may: they would take this look for the process.
        is_there = is_held(run.process_lock)
    # One that could not be stopped is found by the next one, by what is there.
    if not is_there:
        _delete(run)


def _delete(run: Run) -> None:
    # Windows keeps a file that something still looks at: the next one tries again.
    try:
        files.remove_folder(run.folder)
    except OSError:
        with contextlib.suppress(OSError):
            run.told.touch()


def alive(folders: Folders) -> set[str]:
    """Returns the ids of the requests that run now."""
    return {run.id for run in _there(folders) if is_held(run.lock)}


def _there(folders: Folders) -> list[Run]:
    try:
        return [Run(path) for path in sorted(folders.running.iterdir())]
    except OSError:
        return []


def settle(
    folders: Folders, of: str | None = None, but: str | None = None
) -> list[Cut]:
    """Ends what was cut: stops what it left running, and writes how it ended.

    Args:
        folders: this machine's `cela` folder.
        of: a connection, to look only at what was asked of it, however young.
        but: the request that looks, whose lock is its own.

    Returns:
        Each one that had no ending, and with `of` also each one that may have been
        applied, though somebody else wrote its ending. That is told once.

    Raises:
        ActivityError: an ending could not be written.
    """
    said, ends = [], time.monotonic() + _SETTLE_SECONDS
    for run in _there(folders):
        asked = id_time(run.id)
        if asked is None or run.id == but:
            continue
        if of is not None:
            # One with a line of its own was made whole, so it is not one being made.
            record, _ = find_record(folders, run.id)
            if not record.lines or record.lines[0].get("connection") != of:
                continue
        elif datetime.now(UTC) - asked < _YOUNG:
            continue
        try:
            lock = hold(run.lock, "", 0 if of is None else _CHANGE_SECONDS)
        except (HeldError, OSError):
            continue
        with lock:
            if not _is_stopped(run, ends):
                continue
            cut, is_new = _end(folders, run.id)
            waits = cut and cut.outcome == _MAY_BE and not run.told.exists()
            if cut and (is_new or (waits and of is not None)):
                said.append(cut)
        # What it changed is for who asks next of the same connection to know.
        if not waits or of is not None:
            _delete(run)
    return said


def _is_stopped(run: Run, ends: float) -> bool:
    """Stops the process apart of a request, and says whether it is gone."""
    while True:
        try:
            hold(run.process_lock, "").close()
            return True
        except HeldError:
            # By its number only while it holds the lock: later it could be another's.
            with contextlib.suppress(OSError, ValueError):
                stop_group(int(files.read(run.number, 32)))
        except OSError:
            return False
        if time.monotonic() >= ends:
            return False
        time.sleep(_LOOK_SECONDS)


def _end(folders: Folders, request_id: str) -> tuple[Cut | None, bool]:
    """Writes the ending of a request, if it has none.

    Returns:
        How it ended, or None when nothing of it ran, and whether it was written now.
    """
    record, ending = find_record(folders, request_id)
    if not record.lines:
        return None, False
    if ended := record.line("ended"):
        return Cut(request_id, ended.get("connection"), ended["outcome"]), False
    answer = _kept(folders, request_id) or _cut(record)
    connection = record.lines[0].get("connection")
    Activity(folders, ending).write(
        "ended",
        request_id,
        connection=connection,
        outcome=answer.outcome,
        why=answer.why,
    )
    return Cut(request_id, connection, answer.outcome), True


def _kept(folders: Folders, request_id: str) -> Answer | None:
    """Returns the answer that was kept before it was cut, if it was."""
    try:
        return read_answer(files.read(answer_file(folders, request_id)))
    except FileNotFoundError:
        return None
    except (OSError, UnreadableError) as exc:
        return Answer(request_id, "failed", f"its answer cannot be read: {exc}")


def _cut(record: Record) -> Answer:
    """Returns how a request ended that was cut before it had an answer."""
    started = record.line("started")
    if started and isinstance(started.get("verdict"), list):
        why = "it was cut while it ran: look before asking again"
        return Answer(record.id, _MAY_BE, why)
    return Answer(record.id, "interrupted", "it was cut: ask again")
