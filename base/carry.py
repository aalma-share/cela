"""Carries one request to its ending, each step written down before it is taken."""

import re
import shlex
import time
from dataclasses import replace
from typing import Any

from base import apart, files, integrity
from base.activity import Activity, ActivityError, answer_file
from base.config import (
    Connection,
    Connections,
    full_settings,
    read_connections,
)
from base.errors import RefusedError, unforeseen
from base.folders import Folders
from base.integrity import ChangedInstallError
from base.listing import listing, unknown, unusable
from base.request import Answer, Request, answer_bytes
from base.running import Run, running, settle
from base.systems import Outcome, System, systems

# How long a request has when it does not say: less than the two minutes after which an
# agent's terminal cuts a command.
SECONDS = 100
# A text in quotes, a quote with its backslash, or any other backslash.
_QUOTED_OR_BACKSLASH = re.compile(
    r"""("(?:\\.|[^"\\])*"|'[^']*'|\\['"])|\\""", re.DOTALL
)


def carry(folders: Folders, request: Request, began: float) -> Answer:
    """Runs a request, and returns how it ended. Its answer is on the disk by then.

    Args:
        folders: this machine's `cela` folder.
        request: what is asked.
        began: when the command began, by time.monotonic(). Its time counts from there.

    Raises:
        ActivityError: a step could not be written down, so it went no further.
        CelaError: its folder could not be made, and nothing ran.
    """
    with running(folders, request.id) as run:
        return _Carrying(folders, request, run, began).to_its_end()


class _Carrying:
    """One request, on its way."""

    def __init__(
        self, folders: Folders, request: Request, run: Run, began: float
    ) -> None:
        self.folders, self.request, self.run = folders, request, run
        self.began = began
        self.activity = Activity(folders)

    def to_its_end(self) -> Answer:
        request = self.request
        # Before the connections, which are read with the rules of their types.
        connections, changed = Connections({}, {}), None
        try:
            integrity.look(self.folders)
        except ChangedInstallError as exc:
            changed = str(exc)
        else:
            # Once: what is checked is what runs, whatever the page changes meanwhile.
            connections = read_connections(self.folders)
        found = connections.found.get(str(request.connection))
        self._write(
            "received",
            environment=found.environment if found else None,
            request=request.written(),
        )
        try:
            if changed:
                raise RefusedError(changed)
            ended = self._ending(connections, found)
        except RefusedError as exc:
            ended = Outcome("refused", str(exc))
        except ActivityError:
            raise
        except Exception as exc:
            ended = Outcome("failed", unforeseen(exc))
        answer = Answer(request.id, ended.outcome, ended.why, ended.text)
        self._keep(answer)
        self._write(
            "ended",
            outcome=answer.outcome,
            why=answer.why,
            seconds=round(time.monotonic() - self.began, 3),
            rows=ended.rows,
            ran=ended.ran or None,
        )
        return answer

    def _write(self, step: str, **more: Any) -> None:
        connection = self.request.connection
        self.activity.write(step, self.request.id, connection=connection, **more)

    def _keep(self, answer: Answer) -> None:
        path = answer_file(self.folders, answer.id)
        try:
            files.write_new(path, answer_bytes(answer))
        except OSError as exc:
            raise ActivityError(f"{path} could not be written: {exc}") from None

    def _ending(self, connections: Connections, found: Connection | None) -> Outcome:
        if self.request.kind == "list":
            text = listing(self.folders, connections, self.request.args)
            return Outcome("done", text=text)
        if found is None:
            raise RefusedError(unknown(connections, str(self.request.connection)))
        if why := unusable(self.folders, found, connections):
            raise RefusedError(f"{found.name} cannot be used now: {why}")
        settings = full_settings(found, connections.found)
        return self._ask(found, systems()[found.type], settings)

    def _ask(
        self, connection: Connection, system: System, settings: dict[str, Any]
    ) -> Outcome:
        """Checks what is asked, writes down that it starts, and runs it.

        Raises:
            RefusedError: its type refuses it, or an action is not allowed here.
        """
        asked = _asked(self.request, system)
        verdict = system.check().check(asked, settings)
        _, most = system.terms(settings)
        for action in () if verdict == "read" else verdict:
            if action not in connection.allow:
                raise RefusedError(
                    f"{connection.name} only reads but for its exceptions, and"
                    f" {action} is not one of them"
                )
        if verdict != "read":
            self._look_for_one_that_was_cut(connection)
        task = {"type": system.id, "do": "run"}
        places = {"images": str(self.folders.images / self.request.id)}
        places["alone"] = str(self.folders.alone)
        task["with"] = [asked | places, settings, verdict]
        driver = system.library()
        seconds = min(self.request.seconds or SECONDS, most)
        if system.approves:
            # Cut before its own time it would leave its work halfway.
            seconds = most
        try:
            outcome = apart.run(
                self.run,
                task,
                self.began + seconds,
                lambda: self._write("started", verdict=verdict),
                driver.python(self.folders) if driver else None,
            )
        except apart.CrashedError as exc:
            return _unsure(str(exc), verdict)
        if outcome is None:
            why = f"it was still running after {seconds} seconds, so it was stopped"
            return _unsure(f"{why}. {_more_time(seconds, most)}", verdict)
        if outcome.late and outcome.why:
            why = f"{outcome.why}. {_more_time(seconds, most)}"
            return replace(outcome, why=why)
        return outcome

    def _look_for_one_that_was_cut(self, connection: Connection) -> None:
        """Settles the changes cut on a connection, so that none is made again blindly.

        Raises:
            RefusedError: there was one, which may have been applied.
        """
        for cut in settle(self.folders, connection.name, self.request.id):
            if cut.outcome == "may have been applied":
                raise RefusedError(
                    f"{cut}. So this one did not run: look at what that one had done,"
                    " and then ask again"
                )


def _unsure(why: str, verdict: str | list[str]) -> Outcome:
    """Returns the ending of what was stopped, or ended without saying how it went."""
    if verdict == "read":
        return Outcome("failed", why)
    return Outcome("may have been applied", f"{why}. Look before asking again")


def _asked(request: Request, system: System) -> dict[str, Any]:
    """Returns what a request asks, as the check and the run of its type take it.

    Raises:
        RefusedError: its file cannot be read as its type has it.
    """
    args, file = list(request.args), request.file
    if file is None or system.file == "text":
        return {"args": args, "file": file}
    if system.file == "one":
        return {"args": [file.strip(), *args], "file": None}
    # Out of quotes a backslash is one more character, as in a folder of Azure DevOps,
    # but before a quote: shlex would take away the rest of them without a word.
    kept = _QUOTED_OR_BACKSLASH.sub(lambda found: found[1] or r"\\", file)
    try:
        return {"args": [*args, *shlex.split(kept)], "file": None}
    except ValueError:
        raise RefusedError("a quote in the file does not end") from None


def _more_time(seconds: int, most: int) -> str:
    """Returns what to do when the time of a request was not enough."""
    if seconds >= most:
        return f"{seconds} seconds is the most that a request may take there"
    return (
        f"To give it longer, ask again with --seconds {most}, and give the"
        " command that long in your terminal"
    )
