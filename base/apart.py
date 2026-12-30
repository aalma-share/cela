"""Runs one request in a process of its own, which ends if whoever asked is cut.

That process takes a lock and leaves its number before it is given anything, so it is
always found. Its environment is made from a list, and it gets the request by its
standard input. With none, because whoever asked is gone, it runs nothing. Between the
two there is a small one, which stops it as soon as its own input closes.
"""

import contextlib
import importlib
import json
import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, replace
from pathlib import Path
from typing import Any

from base import files, limit, ran
from base.errors import unforeseen
from base.folders import PROGRAM
from base.lock import hold
from base.processes import clean_environment, own_group, stop_group, tied
from base.request import MAX_ANSWER_BYTES, OUTCOMES
from base.running import Run
from base.systems import Outcome

# How long the process has to start, and to end once it is told to.
_START_SECONDS = 30
_STOP_SECONDS = 5
# Kept back of its time, so that it is stopped by the end of it and not after.
_TO_STOP_SECONDS = 2
# So that Ctrl+C is heard on Windows, where a longer wait does not let it in.
_LOOK_SECONDS = 0.05
# What it may bring at most. Each type stops at what an answer may have, and with it
# goes what it says of the commands that ran.
_MAX_BYTES = 2 * MAX_ANSWER_BYTES
_READY = b"ready\n"
# Isolated, with only Cela's own code added to what Python finds.
_START = (
    "import sys; sys.path.insert(0, sys.argv[1]);"
    " from base.apart import main; main(sys.argv[2])"
)


class CrashedError(Exception):
    """The process that ran a request ended without saying how it went."""


def run(
    here: Run,
    task: dict[str, Any],
    ends: float,
    started: Callable[[], None],
    python: Path | None = None,
    stop: threading.Event | None = None,
) -> Outcome | None:
    """Runs a request, and returns how it ended.

    Args:
        here: its folder.
        task: the type, what to do with it, and what it needs.
        ends: until when it may run, by time.monotonic().
        started: writes down that it starts. Nothing is given before it returns.
        python: what runs it, in a type with a driver. If not, it is Cela's own.
        stop: set by somebody else, stops it before its time.

    Returns:
        How it ended, or None when it was stopped, for passing its time or by `stop`.

    Raises:
        OSError: the process could not be started.
        CrashedError: it ended without saying how.
    """
    command = [str(python or sys.executable), "-I", "-c", _START, str(PROGRAM)]
    process = subprocess.Popen(
        tied([*command, str(here.folder)], given_a_line=True),
        cwd=here.files,
        # What a library leaves goes with the folder.
        env=clean_environment(here.files),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        **own_group(),
    )
    output = _Output(process, stop or threading.Event())
    try:
        if not output.wait(output.ready, min(ends, time.monotonic() + _START_SECONDS)):
            if output.stop.is_set():
                return None
            raise CrashedError("the process that runs it did not start in time")
        started()
        # The input stays open: closing it is what stops the process.
        left = ends - time.monotonic()
        task = task | {"seconds": left}
        given = json.dumps(task, allow_nan=False).encode("ascii") + b"\n"
        # One that ended by itself says so by its output.
        with contextlib.suppress(OSError):
            process.stdin.write(given)
            process.stdin.flush()
        if not output.wait(output.ended, ends - min(_TO_STOP_SECONDS, left / 2)):
            return None
    finally:
        with contextlib.suppress(OSError):
            process.stdin.close()
        try:
            process.wait(_STOP_SECONDS)
        except subprocess.TimeoutExpired:
            stop_group(process.pid)
            process.wait()
        output.thread.join(_STOP_SECONDS)
    return _outcome(output.answer())


class _Output:
    """Reads what the process says without holding who asked, which hears Ctrl+C."""

    def __init__(self, process: subprocess.Popen, stop: threading.Event) -> None:
        self.stop = stop
        self.ready = threading.Event()
        self.ended = threading.Event()
        self._process = process
        self._data = bytearray()
        self.thread = threading.Thread(target=self._read, daemon=True)
        self.thread.start()

    def _read(self) -> None:
        with contextlib.suppress(OSError, ValueError), self._process.stdout:
            # One more than an answer may have, so that one too large is known.
            while chunk := self._process.stdout.read1(65536):
                if len(self._data) <= len(_READY) + _MAX_BYTES:
                    self._data += chunk
                if self._data.startswith(_READY):
                    self.ready.set()
        self.ended.set()

    def wait(self, what: threading.Event, ends: float) -> bool:
        while not what.wait(_LOOK_SECONDS):
            if time.monotonic() >= ends or self.stop.is_set():
                return False
            if self.ended.is_set() and not what.is_set():
                return False
        return True

    def answer(self) -> bytes:
        return bytes(self._data).removeprefix(_READY)


def _outcome(data: bytes) -> Outcome:
    """Reads how it ended. What cannot be read is never taken for an answer."""
    if len(data) > _MAX_BYTES:
        raise CrashedError(f"it brought more than the {_MAX_BYTES} bytes of an answer")
    try:
        outcome = Outcome(**json.loads(data))
    except (TypeError, ValueError):
        raise CrashedError("the process that ran it ended before it answered") from None
    if outcome.outcome not in OUTCOMES:
        raise CrashedError("the process that ran it gave no ending that is known")
    return outcome


def main(folder: str) -> None:
    """Runs, in the process apart, the one request it is given. Never returns."""
    # What a library prints is thrown away: only the answer goes where it is read.
    answer = os.fdopen(os.dup(sys.stdout.fileno()), "wb")
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    here = Run(Path(folder))
    lock = hold(here.process_lock, "it is running already")
    files.write_new(here.number, b"%d" % os.getpid())
    answer.write(_READY)
    answer.flush()
    given = sys.stdin.buffer.read()
    try:
        task = json.loads(given)
    except ValueError:
        # Whoever asked was cut before it gave the whole of it.
        os._exit(1)
    limit.begin(task["seconds"])
    try:
        run = importlib.import_module(f"systems.{task['type']}.run")
        outcome = getattr(run, task["do"])(*task["with"])
    except Exception as exc:
        outcome = Outcome("failed", unforeseen(exc))
    # In a type with both, it signs in with a program before it goes by its driver.
    each = [*outcome.ran, *ran.taken()]
    outcome = replace(outcome, late=limit.is_over(), ran=each)
    answer.write(json.dumps(asdict(outcome), allow_nan=False).encode("ascii"))
    answer.close()
    lock.close()
    # At once: a driver's own ending could hold it past its time.
    os._exit(0)
