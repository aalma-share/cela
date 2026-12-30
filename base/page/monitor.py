"""The activity as the page shows it: the agent's and the page's own, filtered here.

It never writes nor keeps a file open, and keeps what it read of each file until the
file changes.
"""

import re
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from statistics import median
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
# How the page names, among the types, what was asked of a connection there is not.
_NO_TYPE = "none"
# The filters that hold for the charts too. Any other would leave out a kind of ending.
_ALSO_CHARTED = ("type", "connection", "environment")
# How many reasons a chart has. The rest of them are only counted.
_MAX_REASONS = 6
# How much of a reason is looked into. What is in quotes goes whole only if they close
# before this, and of many times as much, with many quotes, it would take seconds.
_MAX_REASON = 4000
# Up to how many days each one has its column, and up to how many each week has it.
_BY_DAY, _BY_WEEK = 62, 420
# What is different in each request that ends for the same reason: a text in quotes, an
# id and a long number. An apostrophe inside a word opens no quotes.
_QUOTED = re.compile(r"""(?<!\w)(['"`]).*?\1(?!\w)""")
_ID = re.compile(r"\b(?=[\w-]*\d)[0-9a-fA-F-]{8,}\b|\b\d{5,}\b")
_END_OF_REASON = re.compile(r"; |\. |\n")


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
        is_list: whether it is a `cela list`, which reaches no system.
        connection: its name; `Cela` for a list, which Cela answers itself.
        state: how it ended, or that it has not.
        colour: the page's colour for that state.
        asked: what was asked, whole.
        ran: each command that ran, with its seconds and, if it had one, its exit code.
    """

    record: Record
    by: str
    is_list: bool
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

    @property
    def is_agents(self) -> bool:
        """Whether the agent asked it of a system, and it is over: what is charted."""
        own = self.by == "agent" and not self.is_list
        return own and self.colour in ("OK", "bad")

    @property
    def ending(self) -> str:
        """How the charts count it: whatever went wrong and was not refused failed."""
        if self.is_refused:
            return "refused"
        return "failed" if self.is_problem else "done"

    @property
    def reason(self) -> str | None:
        """How it ended and why, the same for all that ended so for the same."""
        if not self.is_problem:
            return None
        why = (self.why or f"{self.state}, with no reason written")[:_MAX_REASON]
        why = _QUOTED.sub("'…'", why)
        why = _ID.sub("…", _END_OF_REASON.split(why, maxsplit=1)[0])
        return _short(f"{self.ending}: {why}")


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
            **self._about(there, paths),
        }

    def charts(
        self, given: dict[str, str], types: dict[str, str], in_hand: set[str]
    ) -> dict[str, Any]:
        """Returns what the charts are drawn from: what the agent asked of the systems.

        Args:
            given: the days, and the type, connection and environment, if one is wanted.
            types: the type of each connection there is.
            in_hand: what is running now.
        """
        days, now = int(given.get("days") or 0), datetime.now().astimezone()
        since, length = _first_day(days), timedelta(days=days)
        paths = self._paths(days * 2)
        found = [x for x in self._requests(paths, types, in_hand) if x.is_agents]
        there = [x for x in found if x.at.date() >= since]
        only = {name: given.get(name, "") for name in _ALSO_CHARTED}
        kept = [x for x in there if _passes(x, only)]
        # As far into its last day as this one is into today, or it would have more. By
        # the clock on the wall, which may have changed its hour in between.
        until = now.replace(tzinfo=None) - length
        before = [
            x
            for x in found
            if days
            and since - length <= x.at.date() < since
            and x.at.replace(tzinfo=None) <= until
            and _passes(x, only)
        ]
        return {
            "total": len(kept),
            "now": _figures(kept),
            "before": _figures(before) if before else None,
            **_columns(kept, days, now),
            "by_type": _bars(kept, lambda x: x.type or _NO_TYPE),
            "by_connection": [
                bar | {"type": types.get(bar["name"])}
                for bar in _bars(kept, lambda x: x.connection if x.type else None)
            ],
            "reasons": {name: _reasons(kept, name) for name in ("refused", "failed")},
            **self._about(there, paths),
        }

    def _about(self, there: list[_Request], paths: list[Path]) -> dict[str, Any]:
        """Returns what each filter has, and which files could not be read whole."""
        return {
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
    is_list = value.get("kind") == "list"
    if is_list:
        connection = "Cela"
    named = isinstance(connection, str)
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
    return _Request(
        record=record,
        by=by,
        is_list=is_list,
        at=at or datetime.fromtimestamp(0, UTC).astimezone(),
        connection=_name(connection) if named else None,
        type=finds or (types.get(connection) if named else None),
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
        and (given.get("agent") != "1" or request.is_agents)
        and (not given.get("reason") or given["reason"] == request.reason)
        and given.get("type", "") in ("", request.type or _NO_TYPE)
        and given.get("connection", "") in ("", request.connection)
        and given.get("environment", "") in ("", request.environment)
    )


def _figures(there: list[_Request]) -> dict[str, Any]:
    """Returns how many there are, how many ended in each way, and how long they took.

    The time of one that was refused says nothing of how long its system takes.
    """
    took = [x.took for x in there if x.took is not None and not x.is_refused]
    return {
        "all": len(there),
        **{name: 0 for name in ("done", "refused", "failed")},
        **Counter(x.ending for x in there),
        "typical": median(took) if took else None,
        "slowest": max(took, default=None),
    }


def _bars(there: list[_Request], of: Callable[[_Request], Any]) -> list[dict[str, Any]]:
    """Returns the figures of each type or connection, the one with most first."""
    found: dict[Any, list[_Request]] = {}
    for request in there:
        found.setdefault(of(request), []).append(request)
    bars = [{"name": name, **_figures(own)} for name, own in found.items()]
    return sorted(bars, key=lambda bar: (-bar["all"], str(bar["name"])))


def _reasons(there: list[_Request], ending: str) -> dict[str, Any]:
    """Returns why the most ended so, and how many did for any other reason."""
    found = Counter(x.reason for x in there if x.ending == ending)
    # Those with as many go by their name, so that they do not change places.
    top = sorted(found.items(), key=lambda x: (-x[1], str(x[0])))[:_MAX_REASONS]
    return {
        "top": [{"name": name, "all": count} for name, count in top],
        "others": found.total() - sum(count for _, count in top),
    }


def _columns(there: list[_Request], days: int, now: datetime) -> dict[str, Any]:
    """Returns how many ended in each way in each hour, day, week or month.

    A day in which nothing was asked has its column too, with nothing in it.
    """
    today = now.date()
    if days == 1:
        each = "hour"
        moments = [now.replace(hour=hour) for hour in range(now.hour + 1)]
    else:
        first = min((x.at.date() for x in there), default=today)
        first = _first_day(days) if days else first
        length = (today - first).days + 1
        each = "month"
        if length <= _BY_WEEK:
            each = "day" if length <= _BY_DAY else "week"
        moments = [first + timedelta(days=n) for n in range(length)]
    slots = [_column(each, moment) for moment in moments]
    found: dict[str, Counter] = {slot: Counter() for slot in slots}
    for request in there:
        found.setdefault(_column(each, request.at), Counter())[request.ending] += 1
    return {"each": each, "columns": [{"at": at, **n} for at, n in found.items()]}


def _column(each: str, at: date) -> str:
    """Returns when the hour, day, week or month of a moment begins."""
    if each == "hour":
        return f"{at:%Y-%m-%dT%H}:00"
    if each == "week":
        at -= timedelta(days=at.weekday())
    return f"{at:%Y-%m}-01" if each == "month" else f"{at:%Y-%m-%d}"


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
