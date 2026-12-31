"""What the page shows, and what the owner does with it.

Each function takes what the browser sent and returns what it is answered, as JSON. What
comes from the browser is never taken as it is: the config's own reader checks it.
"""

import contextlib
import json
import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from base import VERSION, apart, config_edit, drivers, integrity, ran, update
from base.activity import PAGE, Activity
from base.config import (
    ENVIRONMENTS,
    ConfigError,
    Connection,
    Connections,
    read_app,
    read_connections,
)
from base.errors import CelaError, RefusedError
from base.folders import Folders
from base.listing import searched, unusable
from base.lock import hold
from base.page import agent
from base.page.monitor import Monitor
from base.request import new_id
from base.running import Run, alive, running, settle
from base.systems import Outcome, System, systems
from base.text import safe

# What the activity is looked at by: today, 7 days, 30 days or ever.
DAYS = ("1", "7", "30", "0")
# How long what is told to stop may take, before the owner is told what runs.
_STOP_SECONDS = 15
# How long a test may take, whatever a request of its type may.
_TEST_SECONDS = 300


class PageError(CelaError):
    """What the owner asked of the page could not be done."""


class Page:
    """One page, open. Only one is at a time, so that two never test at once."""

    def __init__(self, folders: Folders) -> None:
        """Takes the page's own part of `temp/`, and ends what was cut.

        Raises:
            CelaError: another page is open.
        """
        self.folders = folders
        own = folders.temp / "page"
        self.lock = hold(own / "page.lock", "the page is open already, in its window")
        # One that cannot have its ending shows as unfinished, and the page opens.
        with contextlib.suppress(CelaError):
            settle(folders)
        self.monitor = Monitor(folders)
        # When it opens, whenever the last time was.
        with contextlib.suppress(integrity.ChangedInstallError):
            integrity.look(folders, now=True)
        self._testing = threading.Lock()
        # Stops the test or the look that runs. An installation goes to its end.
        self._stop = threading.Event()
        # Between reading a connection file and writing it, against the page itself.
        self._saving = threading.Lock()
        # Whether there is a newer version, which is asked apart: it may take a while.
        self.newer: dict[str, Any] = {"looked": False, "why": None, "found": None}
        threading.Thread(target=self._look_for_newer, daemon=True).start()
        self.shows = {
            "state": self.state,
            "activity": self.activity,
            "charts": self.charts,
            "request": self.request,
            "commands": self.commands,
            "runbook": self.runbook,
            "settings": self.settings,
        }
        self.does = {
            "save": self.save,
            "pause": self.pause,
            "approve": self.approve,
            "test": self.test,
            "find": self.find,
            "stop": self.stop,
            "install": self.install,
            "sign-in": self.sign_in,
            "repository": self.repository,
            "permissions": self.permissions,
        }

    def close(self, say: Callable[[str], None]) -> None:
        """Stops what runs, but for an installation, and lets another one open."""
        self._stop.set()
        if not self._testing.acquire(timeout=_STOP_SECONDS):
            say("a driver is being installed: this ends when that does")
            self._testing.acquire()
        self.lock.close()

    def mark(self) -> object:
        """Returns what changes whenever there is something new to show."""
        return (
            _stamps(self.folders.config, "*.toml", "*/*.toml"),
            _stamps(self.folders.program, "in-use"),
            _stamps(self.folders.temp, self.folders.looked.name),
            *(_stamps(x, "settings*.json") for x in agent.watched(self.folders)),
            frozenset(alive(self.folders)),
            self.newer["looked"],
            self.monitor.mark(),
        )

    def _look_for_newer(self) -> None:
        why = found = None
        try:
            found = update.newer()
        except CelaError as exc:
            why = str(exc)
        self.newer = {"looked": True, "why": why, "found": found}

    def state(self, _: dict[str, Any]) -> dict[str, Any]:
        """Returns everything the page shows but the activity.

        Raises:
            CelaError: this install was changed, so what it says of itself may not be
                true, or what it shows cannot be read.
        """
        looked = integrity.look(self.folders)
        client = read_app(self.folders)
        # Before what they tell apart: a change in between is then known at a save.
        marks = {kind: self._mark(kind) for kind in systems()}
        connections = read_connections(self.folders)
        tests = self.monitor.tests()
        worked = self.monitor.worked()
        types = _types(connections)
        running_now = alive(self.folders)
        return {
            "version": VERSION,
            "in_use": update.in_use(self.folders) or VERSION,
            "newer": self.newer,
            "looked": looked and looked.isoformat(),
            "leftovers": [
                str(path) for path in self.folders.leftovers if path.exists()
            ],
            "running": len(running_now),
            "client": client,
            "folder": str(self.folders.root),
            "environments": ENVIRONMENTS,
            "types": [_type(system) for system in systems().values()],
            "drivers": [self._driver(each) for each in _drivers()],
            "marks": marks,
            "agent": agent.shown(self.folders, types.values()),
            "mistakes": connections.mistakes,
            "problem": self.monitor.last_problem(types, running_now),
            "connections": [
                _connection(each, tests.get(each.name), worked.get(each.name))
                | {"unapproved": _unapproved(each)}
                for each in connections.found.values()
            ],
        }

    def activity(self, given: dict[str, str]) -> dict[str, Any]:
        """Returns what a view of the activity shows, with its filters."""
        return self._of_days(self.monitor.activity, given)

    def charts(self, given: dict[str, str]) -> dict[str, Any]:
        """Returns what the charts of the activity are drawn from."""
        return self._of_days(self.monitor.charts, given)

    def _of_days(
        self, look: Callable[..., dict[str, Any]], given: dict[str, str]
    ) -> dict[str, Any]:
        if given.get("days") not in DAYS:
            raise PageError(f"the days are one of {', '.join(DAYS)}")
        types = _types(read_connections(self.folders))
        return look(given, types, alive(self.folders))

    def request(self, given: dict[str, str]) -> dict[str, Any]:
        """Returns one request in full."""
        types = _types(read_connections(self.folders))
        return self.monitor.request(given, types, alive(self.folders))

    def commands(self, given: dict[str, str]) -> dict[str, dict[str, str]]:
        """Returns every command that a type reads, with its options, by their lines.

        Apart from the rest: there can be over a thousand, and only an update changes
        them.
        """
        system = systems().get(given.get("type", ""))
        if system is None:
            raise PageError("there is no type of system with that name")
        return system.commands

    def runbook(self, given: dict[str, Any]) -> dict[str, Any]:
        """Returns all that a connection runs, for the owner to read and approve."""
        return self._what_it_runs(self._found(given.get("name")))

    def approve(self, given: dict[str, Any]) -> dict[str, Any]:
        """Lets a connection run what the page showed, and only that."""
        before = self._found(given.get("was"))
        runs = self._what_it_runs(before)["fingerprint"]
        if runs is None or runs != given.get("fingerprint"):
            raise PageError(
                "one of its files changed since the page showed them, so nothing was"
                " approved: look at them as they are now"
            )
        allows = {"allow": list(systems()[before.type].exceptions), "approved": runs}
        value = config_edit.written(before) | allows
        return self._saved(before.type, before.name, value, given)

    def _what_it_runs(self, connection: Connection) -> dict[str, Any]:
        system = systems()[connection.type]
        if not system.approves:
            raise PageError(f"{connection.name} runs nothing that is approved")
        return system.check().shown(connection.settings)

    def sign_in(self, given: dict[str, Any]) -> dict[str, Any]:
        """Opens a terminal where the owner types a connection's password, once."""
        return self._in_a_terminal("sign-in", self._found(given.get("was")).name)

    def _in_a_terminal(self, *words: str) -> dict[str, Any]:
        if sys.platform != "win32":
            raise PageError(f"run cela {' '.join(words)} in a terminal")
        # It stays open once it ends, so that what it said can be read.
        console = os.environ.get("COMSPEC", "cmd.exe")
        command = [console, "/k", str(self.folders.program / "cela.cmd"), *words]
        try:
            subprocess.Popen(command, creationflags=subprocess.CREATE_NEW_CONSOLE)
        except OSError as exc:
            raise PageError(f"no terminal could be opened: {exc.strerror}") from None
        return {}

    def _mark(self, kind: str) -> str | None:
        try:
            return config_edit.see(self.folders, kind).mark()
        except ConfigError:
            # It cannot be read, which the mistakes say, so nothing is saved in it.
            return None

    def save(self, given: dict[str, Any]) -> dict[str, Any]:
        """Adds a connection, or changes one. Its pause stays."""
        kind, was = _text(given, "type"), given.get("was")
        system = systems().get(kind)
        if system is None:
            raise PageError("there is no such type of system")
        value = {"name": _text(given, "name")}
        if system.environment:
            value["environment"] = _text(given, "environment")
        value["about"] = _text(given, "about")
        for field in system.fields:
            text = _text(given, field.key)
            parts = [part.strip() for part in text.split(",")]
            value[field.key] = [x for x in parts if x] if field.list else text
        before = self._found(was) if was is not None else None
        if before is not None:
            value["paused"] = before.paused
        if system.approves:
            # What was approved is of these settings, and of no others.
            same = before and all(
                before.settings[x.key] == value[x.key] for x in system.fields
            )
            if same:
                value["allow"] = list(before.allow)
                value["approved"] = before.settings["approved"] or ""
        elif system.exceptions:
            ticked = given.get("allow")
            if not isinstance(ticked, list):
                raise PageError("it does not say its exceptions")
            value["allow"] = [each for each in system.exceptions if each in ticked]
        return self._saved(kind, was, value, given)

    def pause(self, given: dict[str, Any]) -> dict[str, Any]:
        """Pauses a connection, or has it work again."""
        before = self._found(given.get("was"))
        value = config_edit.written(before) | {"paused": given.get("paused") is True}
        return self._saved(before.type, before.name, value, given)

    def repository(self, given: dict[str, Any]) -> dict[str, Any]:
        """Has the page show what the agent may do in a repository, or no longer."""
        with self._saving:
            agent.name(
                self.folders, _text(given, "folder"), given.get("forget") is True
            )
        return {}

    def settings(self, given: dict[str, Any]) -> dict[str, Any]:
        """Returns the whole file of a repository's permissions, only when asked."""
        return {"text": agent.whole(self.folders, given.get("folder"))}

    def permissions(self, given: dict[str, Any]) -> dict[str, Any]:
        """Says what a change of a repository's permissions would be, or makes it."""
        with self._saving:
            return agent.change(self.folders, given)

    def _saved(
        self, kind: str, was: str | None, value: dict[str, Any], given: dict[str, Any]
    ) -> dict[str, Any]:
        value = {
            key: each for key, each in value.items() if each not in ("", [], False)
        }
        mark = _text(given, "mark")
        with self._saving:
            made = config_edit.save(self.folders, kind, was, value, mark)
        return {"name": made.name}

    def _found(self, name: object) -> Connection:
        connection = read_connections(self.folders).found.get(str(name))
        if connection is None:
            raise PageError("that connection is not in its file any more: look again")
        return connection

    def test(self, given: dict[str, Any]) -> dict[str, Any]:
        """Runs the one fixed read of a connection's type, written down first."""
        connection = self._found(given.get("was"))
        if why := unusable(self.folders, connection):
            raise PageError(f"{connection.name} cannot be tested: {why}")
        # What was tested goes with it: changed since, it counts as not tested.
        settings = connection.settings
        of = {"connection": connection.name}
        system = systems()[connection.type]
        with self._alone():
            outcome = self._run(system, "test", [settings], of, settings=settings)
        return {
            "outcome": outcome.outcome,
            "why": safe(outcome.why) if outcome.why else outcome.why,
            "text": safe(outcome.text) if outcome.text else outcome.text,
        }

    def find(self, given: dict[str, Any]) -> dict[str, Any]:
        """Looks for what a new connection of a type could be of.

        A type that would have to look in many places gives those first, each with what
        `within` is to say, and looks only in the one that the owner chose.
        """
        system = systems().get(_text(given, "type"))
        if system is None or not system.finds:
            raise PageError("there is nothing to look for of that type")
        with self._alone():
            of = {"finds": system.id}
            # Written before it runs, so where it looked is known if it is stopped.
            where = {"within": _text(given, "within")} if "within" in given else {}
            outcome = self._run(system, "find", list(where.values()), of, **where)
        return {"why": outcome.why, "found": json.loads(outcome.text or "[]")}

    def stop(self, given: dict[str, Any]) -> dict[str, Any]:
        """Stops the look that runs, and returns once it has ended."""
        del given
        self._stop.set()
        with self._testing:
            return {}

    def install(self, given: dict[str, Any]) -> dict[str, Any]:
        """Installs a driver, written down first."""
        driver = {each.id: each for each in _drivers()}.get(_text(given, "driver"))
        if driver is None:
            raise PageError("there is no such driver")

        def bring(run: Run, started: Callable[[], None]) -> Outcome:
            started()
            try:
                drivers.install(self.folders, driver, run.files)
            except (CelaError, OSError) as exc:
                return Outcome("failed", str(exc), ran=ran.taken())
            return Outcome("done", ran=ran.taken())

        of = {"driver": driver.name, "version": driver.version}
        with self._alone():
            if driver.is_installed(self.folders):
                return {"outcome": "done", "why": None}
            outcome = self._written_down(of, bring)
        return {"outcome": outcome.outcome, "why": outcome.why}

    def _driver(self, driver: drivers.Driver) -> dict[str, Any]:
        return {
            "id": driver.id,
            "name": driver.name,
            "version": driver.version,
            "maker": driver.maker,
            "licence": driver.licence,
            "size": driver.size,
            "from": driver.hosts,
            "page": driver.page,
            "installed": driver.is_installed(self.folders),
        }

    @contextlib.contextmanager
    def _alone(self) -> Iterator[None]:
        """Lets one thing of the page's run at a time, until its ending is written.

        Raises:
            CelaError: another one runs, or this install was changed.
        """
        integrity.look(self.folders)
        if not self._testing.acquire(blocking=False):
            raise PageError(
                "a test, a look for what to add or the installation of a driver is"
                " running: wait for it"
            )
        self._stop.clear()
        try:
            yield
        finally:
            self._testing.release()

    def _run(
        self,
        system: System,
        do: str,
        given: list[Any],
        of: dict[str, str],
        **more: Any,
    ) -> Outcome:
        """Runs a fixed read of a type, and writes it down.

        Args:
            system: the type.
            do: which of its reads.
            given: what it takes.
            of: what the two lines of the activity say it was of.
            **more: what the first of them says besides.
        """
        task = {"type": system.id, "do": do, "with": given}
        # What there is to add is found with no driver, which may not be there yet.
        driver = system.library() if do != "find" else None
        python = driver.python(self.folders) if driver else None

        seconds = min(system.seconds, _TEST_SECONDS)

        def read(run: Run, started: Callable[[], None]) -> Outcome:
            try:
                ends = time.monotonic() + seconds
                outcome = apart.run(run, task, ends, started, python, self._stop)
            except (apart.CrashedError, OSError) as exc:
                return Outcome("failed", str(exc))
            if outcome is None and self._stop.is_set():
                return Outcome("interrupted", "the owner stopped it")
            if outcome is None:
                why = f"it did not end in {seconds} seconds, so it was stopped"
                return Outcome("failed", why)
            return outcome

        return self._written_down(of, read, verdict="read", **more)

    def _written_down(
        self,
        of: dict[str, str],
        does: Callable[[Run, Callable[[], None]], Outcome],
        **more: Any,
    ) -> Outcome:
        """Does something of the page's own, with its two lines in the activity.

        Args:
            of: what both lines say it was of.
            does: does it, in the folder it is given, once it has called what it is
                given besides, which writes the first.
            **more: what the first says besides.
        """
        activity, number = Activity(self.folders, PAGE), new_id(datetime.now(UTC))

        def started() -> None:
            activity.write("started", number, **of, **more)

        began = time.monotonic()
        with running(self.folders, number) as run:
            outcome = does(run, started)
            activity.write(
                "ended",
                number,
                **of,
                outcome=outcome.outcome,
                why=outcome.why,
                seconds=round(time.monotonic() - began, 3),
                ran=outcome.ran or None,
            )
        return outcome


def _drivers() -> list[drivers.Driver]:
    """Returns every driver that a type is reached with, each one once."""
    found = {system.driver: system.library() for system in systems().values()}
    return [driver for driver in found.values() if driver]


def _types(connections: Connections) -> dict[str, str]:
    """Returns the type of each connection there is."""
    return {name: each.type for name, each in connections.found.items()}


def _text(given: dict[str, Any], key: str) -> str:
    value = given.get(key, "")
    if not isinstance(value, str):
        raise PageError(f"{key} is text")
    return value.strip()


def _type(system: System) -> dict[str, Any]:
    return {
        "id": system.id,
        "name": system.name,
        "group": system.group,
        "about": system.about,
        "environment": system.environment,
        "reads": system.reads,
        "commands": sum(map(len, system.commands.values())),
        "exceptions": system.exceptions,
        "never": system.never,
        "finds": system.finds,
        "adds": system.adds,
        "takes": system.takes,
        "driver": system.driver or None,
        "approves": system.approves,
        "fields": [vars(field) for field in system.fields],
    }


def _connection(
    connection: Connection, test: dict[str, Any] | None, worked: str | None
) -> dict[str, Any]:
    """Returns a connection as the page shows it, with how its last test went."""
    tested = test is not None and test["settings"] == connection.settings
    system = systems()[connection.type]
    return {
        "name": connection.name,
        "type": connection.type,
        "environment": connection.environment,
        "about": connection.about,
        "allow": connection.allow,
        "paused": connection.paused,
        "settings": connection.settings,
        "password": system.password if system.login(connection.settings) else None,
        "file": config_edit.connection_text(config_edit.written(connection)),
        "searched": searched(connection),
        "tested": test["outcome"] if tested else None,
        "why": safe(test["why"]) if tested and test["why"] else None,
        "worked": worked,
    }


def _unapproved(connection: Connection) -> str | None:
    """Returns why what a connection runs is not approved, or None when it is."""
    try:
        systems()[connection.type].terms(connection.settings)
    except RefusedError as exc:
        return safe(str(exc))
    return None


def _stamps(folder: Path, *patterns: str) -> tuple:
    """Returns what tells a folder's files as they are now from any others."""
    found = []
    for pattern in patterns:
        for path in folder.glob(pattern):
            try:
                info = path.stat()
            except OSError:
                continue
            found.append((str(path), info.st_mtime_ns, info.st_size))
    return tuple(sorted(found))
