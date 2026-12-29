"""The activity as the page shows it: the agent's and the page's own, filtered here.

It never writes nor keeps a file open, and keeps what it read of each file until the
file changes.
"""

import re
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from base import files
from base.activity import AGENT, PAGE
from base.activity_reader import Record, places, read_lines
from base.errors import CelaError
from base.folders import Folders
from base.request import NAME, UnreadableError, id_time, read_answer
from base.systems import systems
from base.text import one_line, safe

# How many rows the page draws, and how much of a request each of them shows.
MAX_ROWS = 500
# How much of an answer the page shows: a browser stops with one of many MB.
_MAX_SHOWN = 1024 * 1024
# In what a version of before left of a copy of a repository, what is after it is files.
_CARRIED = "\n\x00files\x00"
_MAX_ROW_TEXT = 300
_FILE = re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2})(\.page)?\.jsonl")
# A file's day is the one it was asked in, in UTC, and the page goes by this machine's.
_DAYS_BEFORE = timedelta(days=2)


class MonitorError(CelaError):
    """What was asked of the activity is not there."""


@dataclass
class _File:
    """What was read of a file, while it has not changed."""

    stamp: tuple[int, int]
    records: dict[str, Record] = field(default_factory=dict)
    broken: str | None = None


@dataclass(frozen=True)
class _Request:
    """One request, or one test of the page's, as the page shows it.

    Attributes:
        by: who asked: `agent` or `page`.
        connection: its name; `Cela` for a list, which Cela answers itself.
        state: how it ended, or that it has not.
        colour: the page's colour for that state.
        asked: what was asked, whole.
        ran: each command that ran, with its seconds and, if it had one, its exit code.
    """

    record: Record
    by: str
    at: datetime
    connection: str | None
    type: str | None
    environment: str | None
    state: str
    colour: str
    why: str | None
    asked: str
    changes: tuple[str, ...]
    took: float | None
    rows: int | None
    ran: list[dict[str, Any]]

    @property
    def is_problem(self) -> bool:
        return self.colour == "bad"

    @property
    def is_refused(self) -> bool:
        return self.state.startswith("refused") or self.state == "unreadable"


class Monitor:
    """Every step written on this machine."""

    def __init__(self, folders: Folders) -> None:
        self.folders = folders
        self._read: dict[Path, _File] = {}

    def mark(self) -> tuple:
        """Returns what changes whenever a step is written."""
        return tuple((x.name, _stamp(x)) for x in _files(self.folders.activity))

    def tests(self) -> dict[str, dict[str, Any]]:
        """Returns the last test of each connection: what it tested and how it went."""
        found = {}
        for record in self._tests():
            started, ended = record.line("started"), record.line("ended")
            # One that was cut says nothing of the connection.
            if started and ended and ended.get("outcome") != "interrupted":
                found[started.get("connection")] = {
                    "settings": started.get("settings"),
                    "outcome": ended.get("outcome"),
                    "why": ended.get("why"),
                }
        return found

    def _tests(self) -> Iterator[Record]:
        for path in _files(self.folders.activity):
            if path.name.endswith(PAGE):
                yield from self._file(path).records.values()

    def worked(self) -> dict[str, str]:
        """Returns when each connection last did what it was asked, of late."""
        found: dict[str, str] = {}
        for path in _files(self.folders.activity):
            for record in self._file(path).records.values():
                ended = record.line("ended")
                name = ended.get("connection") if ended else None
                if isinstance(name, str) and ended.get("outcome") == "done":
                    found[name] = max(found.get(name, ""), ended["at"])
        return found

    def last_problem(
        self, types: dict[str, str], in_hand: set[str]
    ) -> dict[str, Any] | None:
        """Returns the last request of the agent's, of late, that did not end well."""
        there = self._requests(self._paths(1), types, in_hand)
        bad = [x for x in there if x.is_problem and x.by == "agent"]
        if not bad:
            return None
        last = max(bad, key=lambda x: x.at)
        return _drawn(_row(last)) | {"why": last.why and safe(last.why)}

    def activity(
        self, given: dict[str, str], types: dict[str, str], in_hand: set[str]
    ) -> dict[str, Any]:
        """Returns the rows of one of the three views, with what each filter has.

        Args:
            given: the view and the filters, as the page's address has them.
            types: the type of each connection there is.
            in_hand: what is running now.
        """
        days = int(given.get("days") or 0)
        since = _first_day(days)
        paths = self._paths(days)
        there = [
            x for x in self._requests(paths, types, in_hand) if x.at.date() >= since
        ]
        kept = [x for x in there if _passes(x, given)]
        words = given.get("text", "").lower()
        rows = [
            row
            for request in kept
            for row, text in _rows(request, given.get("view"))
            if words in text.lower()
        ]
        rows.sort(key=lambda row: row["at"], reverse=given.get("oldest") != "1")
        totals: dict[str, Counter] = {}
        for row in rows:
            totals.setdefault(row["day"], Counter())[row["state"]] += 1
        return {
            "rows": [_drawn(row) for row in rows[:MAX_ROWS]],
            "total": len(rows),
            "days": totals,
            "counts": {
                "all": len(there),
                "problems": sum(x.is_problem for x in there),
                "refused": sum(x.is_refused for x in there),
                "changes": sum(bool(x.changes) for x in there),
            },
            "types": _there_are(x.type for x in there),
            "connections": _there_are(x.connection for x in there),
            "environments": _there_are(x.environment for x in there),
            "broken": {
                self._name(path): broken
                for path in paths
                if (broken := self._file(path).broken)
            },
        }

    def request(
        self, given: dict[str, str], types: dict[str, str], in_hand: set[str]
    ) -> dict[str, Any]:
        """Returns a request in full, with its lines and its answer as they are.

        Raises:
            MonitorError: there is no such request.
        """
        number = given.get("id", "")
        asked = id_time(number)
        if asked is None:
            raise MonitorError("that is not the id of a request")
        day = f"{asked:%Y-%m-%d}"
        lines, found = [], Record(number)
        by = "agent"
        for ending in (AGENT, PAGE):
            for path in places(self.folders, "activity", day + ending):
                for at, raw in enumerate(_read(path).split(b"\n"), 1):
                    for line in read_lines(raw):
                        if line["id"] == number:
                            by = "page" if ending == PAGE else by
                            found.lines.append(line)
                            shown = safe(raw.decode("utf-8", "replace"))
                            lines.append(
                                {"file": self._name(path), "line": at, "text": shown}
                            )
        if not found.lines:
            raise MonitorError(f"the activity has nothing of {number}")
        request = _request(found, by, types, in_hand)
        return _drawn(_row(request)) | {
            "by": by,
            "why": request.why and safe(request.why),
            "asked": safe(request.asked),
            "ran": [x | {"command": safe(str(x.get("command")))} for x in request.ran],
            "steps": [_drawn(x) for x, _ in _rows(request, "steps")],
            "lines": lines,
            "answer": self._answer(number, day),
        }

    def _answer(self, number: str, day: str) -> dict[str, Any] | None:
        """Returns the answer's file as it is, and the text it brought."""
        for folder in places(self.folders, "answers", day):
            path = folder / f"{number}.json"
            broken, data, brought = None, b"", None
            try:
                data = files.read(path)
                brought = read_answer(data).text
            except FileNotFoundError:
                continue
            except OSError as exc:
                broken = f"it cannot be read: {exc.strerror or exc}"
            except UnreadableError as exc:
                broken = f"it is not one: {exc}"
            raw = data.decode("utf-8", "replace")
            if brought and _CARRIED in brought:
                # A copy of a repository: only what is said of it is for reading.
                brought = brought.partition(_CARRIED)[0]
                raw = "It carries files of a repository, so it is not shown."
            return {
                "file": self._name(path),
                "bytes": len(data),
                "raw": safe(raw[:_MAX_SHOWN]),
                "text": brought and safe(brought[:_MAX_SHOWN]),
                "cut": len(raw) > _MAX_SHOWN,
                "text_cut": bool(brought) and len(brought) > _MAX_SHOWN,
                "broken": broken,
            }
        return None

    def _name(self, path: Path) -> str:
        return path.relative_to(self.folders.logs).as_posix()

    def _paths(self, days: int) -> list[Path]:
        """Returns the files that can have what came in the last days, or in any."""
        paths = _files(self.folders.activity)
        for month in _there(self.folders.history):
            paths += _files(month / "activity")
        if not days:
            return paths
        first = (_first_day(days) - _DAYS_BEFORE).isoformat()
        return [path for path in paths if path.name[:10] >= first]

    def _requests(
        self, paths: list[Path], types: dict[str, str], in_hand: set[str]
    ) -> list[_Request]:
        """Returns one request for each id in the files."""
        found: dict[str, tuple[str, Record]] = {}
        for path in paths:
            by = "page" if path.name.endswith(PAGE) else "agent"
            for number, record in self._file(path).records.items():
                if number in found:
                    record = Record(number, found[number][1].lines + record.lines)
                found[number] = (by, record)
        return [_request(record, by, types, in_hand) for by, record in found.values()]

    def _file(self, path: Path) -> _File:
        stamp = _stamp(path)
        kept = self._read.get(path)
        if kept is None or kept.stamp != stamp:
            kept = _File(stamp)
            try:
                data = files.read(path)
            except FileNotFoundError:
                # It has just gone to the history.
                return kept
            except OSError as exc:
                kept.broken = f"it cannot be read: {exc.strerror or exc}"
                return kept
            lines = read_lines(data)
            for line in lines:
                kept.records.setdefault(line["id"], Record(line["id"])).lines.append(
                    line
                )
            cut = sum(bool(raw.strip()) for raw in data.split(b"\n")) - len(lines)
            if cut:
                kept.broken = f"{cut} of its lines are cut"
            self._read[path] = kept
        return kept


def _first_day(days: int) -> date:
    """Returns the first of the last days, today included, or any day when it is 0."""
    return date.today() - timedelta(days=days - 1) if days else date.min


def _request(
    record: Record, by: str, types: dict[str, str], in_hand: set[str]
) -> _Request:
    """Puts together what the lines of one request say."""
    received, started, ended = map(record.line, ("received", "started", "ended"))
    unreadable = record.line("unreadable")
    first = received or started or record.lines[0]
    value = received.get("request") if received else None
    value = value if isinstance(value, dict) else {}
    connection = first.get("connection")
    if value.get("kind") == "list":
        connection = "Cela"
    state, colour = _state(record, by, in_hand)
    verdict = started.get("verdict") if started else None
    ended = ended or {}
    at = _moment(first["at"])
    finds = _text(started.get("finds")) if started else None
    asked = "Test" if by == "page" else _asked(value)
    if finds:
        within = _text(started.get("within"))
        asked = f"Look for what there is to add{f' in {within}' if within else ''}"
    if started and (driver := _text(started.get("driver"))):
        asked = f"Install {driver} {_text(started.get('version'))}"
    ran = ended.get("ran")
    ran = [x for x in ran if isinstance(x, dict)] if isinstance(ran, list) else []
    if started and not ran:
        # A type that is not reached by commands: what was asked is what ran.
        ran = [{"command": asked, "seconds": ended.get("seconds")}]
    return _Request(
        record=record,
        by=by,
        at=at or datetime.fromtimestamp(0, UTC).astimezone(),
        connection=_name(connection) if isinstance(connection, str) else None,
        type=finds or types.get(str(connection)),
        environment=_text(received.get("environment")) if received else None,
        state=state,
        colour=colour,
        why=_text(ended.get("why")) or _text((unreadable or {}).get("why")),
        asked=asked,
        changes=tuple(map(str, verdict)) if isinstance(verdict, list) else (),
        took=_number(ended.get("seconds")),
        rows=_number(ended.get("rows")),
        ran=ran,
    )


def _name(connection: str) -> str:
    """Returns a connection's name; one that is not a name, as the page may show it."""
    return connection if NAME.fullmatch(connection) else _short(connection)


def _state(record: Record, by: str, in_hand: set[str]) -> tuple[str, str]:
    """Returns how a request ended, or that it has not, with its colour."""
    ended = record.line("ended")
    if ended is None:
        if record.line("unreadable"):
            return "unreadable", "bad"
        if record.line("received") is None and by == "agent":
            return "repeated", "off"
        # Only who runs it holds its lock.
        return ("running", "warn") if record.id in in_hand else ("unfinished", "bad")
    outcome = str(ended.get("outcome"))
    return outcome, "OK" if outcome == "done" else "bad"


def _asked(value: dict[str, Any]) -> str:
    """Returns what was asked, as it was typed, with the file that was given to it."""
    args = value.get("args")
    said = " ".join(map(str, args)) if isinstance(args, list) else ""
    if value.get("kind") == "list":
        said = f"list {said}".strip()
    file = (_text(value.get("file")) or "").partition(_CARRIED)[0]
    return "\n".join(x for x in (said, file) if x)


def _passes(request: _Request, given: dict[str, str]) -> bool:
    return (
        (given.get("problems") != "1" or request.is_problem)
        and (given.get("refused") != "1" or request.is_refused)
        and (given.get("changes") != "1" or bool(request.changes))
        and given.get("type", "") in ("", request.type)
        and given.get("connection", "") in ("", request.connection)
        and given.get("environment", "") in ("", request.environment)
    )


def _rows(request: _Request, view: str | None) -> Iterator[tuple[dict[str, Any], str]]:
    """Returns the rows of a request in a view, each with the text to search in it."""
    row = _row(request)
    system = systems().get(request.type or "")
    name = system.name if system else ""
    about = (request.record.id, request.connection, name, request.asked, request.state)
    text = " ".join(x for x in (*about, request.why, *request.changes) if x)
    if view == "ran":
        for at, each in enumerate(request.ran):
            command = str(each.get("command"))
            key = f"{request.record.id} {at}"
            more = {"key": key, "asked": command, "program": name}
            more["took"] = _number(each.get("seconds"))
            yield row | more, f"{text} {command}"
    elif view == "steps":
        for at, line in enumerate(request.record.lines):
            said = _said(line)
            key = f"{request.record.id} {at}"
            when = _moment(line["at"]) or request.at
            more = {"key": key, "step": line["step"], "said": said}
            more |= {"at": when.isoformat(), "day": when.date().isoformat()}
            yield row | more, f"{text} {line['step']} {said}"
    else:
        yield row, text


def _row(request: _Request) -> dict[str, Any]:
    return {
        "key": request.record.id,
        "id": request.record.id,
        "at": request.at.isoformat(),
        "day": request.at.date().isoformat(),
        "connection": request.connection,
        "type": request.type,
        "environment": request.environment,
        "state": request.state,
        "colour": request.colour,
        "asked": request.asked,
        "changes": request.changes,
        "took": request.took,
        "rows": request.rows,
    }


def _drawn(row: dict[str, Any]) -> dict[str, Any]:
    """Returns a row as it is drawn. Only for those that are: it is what takes time."""
    long = {name: _short(row[name]) for name in ("asked", "said") if name in row}
    return row | long


def _said(line: dict[str, Any]) -> str:
    """Returns in a few words what a step says besides its name."""
    step, why = line["step"], _text(line.get("why"))
    if step == "started":
        verdict = line.get("verdict")
        if isinstance(verdict, list):
            return "by an exception: " + ", ".join(map(str, verdict))
        return "it only reads"
    if step == "ended":
        outcome = str(line.get("outcome"))
        return f"{outcome}: {why}" if why else outcome
    if step == "answered":
        return f"{line.get('bytes')} bytes"
    if step == "repeated":
        return "a copy of it came, and did not run"
    return why or ""


def _short(text: str) -> str:
    """Returns the beginning of a text on one line, as a row shows it."""
    return one_line(" ".join(text[: _MAX_ROW_TEXT * 2].split()))[:_MAX_ROW_TEXT]


def _there_are(values: Iterable[str | None]) -> list[str]:
    return sorted({value for value in values if value})


def _text(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _number(value: object) -> Any:
    return value if type(value) in (int, float) else None


def _moment(value: object) -> datetime | None:
    """Returns a time of the activity in this machine's own zone."""
    try:
        return datetime.fromisoformat(str(value)).astimezone()
    except (ValueError, OverflowError, OSError):
        return None


def _files(folder: Path) -> list[Path]:
    return [path for path in _there(folder) if _FILE.fullmatch(path.name)]


def _there(folder: Path) -> list[Path]:
    try:
        return sorted(folder.iterdir())
    except OSError:
        return []


def _read(path: Path) -> bytes:
    try:
        return files.read(path)
    except OSError:
        return b""


def _stamp(path: Path) -> tuple[int, int]:
    try:
        info = path.stat()
    except OSError:
        return (0, 0)
    return (info.st_mtime_ns, info.st_size)
