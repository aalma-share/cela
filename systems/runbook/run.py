"""Runs a runbook that the owner approved.

It runs from a copy that has its own files and no other, made of what was read when its
fingerprint was looked at. Where it goes and how it signs in is the script's own matter:
Cela gives it nothing but the options that it was asked with.
"""

import contextlib
import hashlib
import os
import re
import subprocess
import time
from pathlib import Path
from typing import Any

from base import limit
from base.errors import RefusedError
from base.lock import HeldError, hold
from base.processes import own_group, tied
from base.ran import HIDDEN
from base.request import MAX_ANSWER_BYTES
from base.systems import Outcome
from systems.azure import cli
from systems.runbook.check import approved, asked
from systems.sql.answer import MAX_BYTES, beginning

# What the Azure CLI gives a script to sign in with, should it ever print it.
# The shortest beginning that one has is of 20 letters. A name such as dbo.KeyJoin.id
# has those three letters too.
_TOKEN = re.compile(r"eyJ[\w-]{15,}(?:\.[\w-]*){2,}")
_STOP_SECONDS = 5


def run(request: dict[str, Any], settings: dict[str, Any], verdict: object) -> Outcome:
    """Runs it, once it is looked at again: what is run is what is read here."""
    del verdict
    ran: list[dict[str, Any]] = []
    try:
        # Two at once would write in the same tables.
        with _alone(Path(request["alone"]), Path(settings["file"])):
            runbook = asked(request, settings)
            where = runbook.copy_to(Path.cwd() / "runbook")
            command = [str(runbook.program), *runbook.words, *request["args"]]
            return _run(command, where, ran)
    except (RefusedError, HeldError) as exc:
        return Outcome("refused", str(exc), ran=ran)


def test(settings: dict[str, Any]) -> Outcome:
    """Says whether it could run, and runs nothing of it."""
    try:
        approved(settings)
    except RefusedError as exc:
        return Outcome("failed", str(exc))
    return Outcome("done", text="It is as you approved it. Nothing of it was run.")


def _alone(folder: Path, runbook: Path) -> Any:
    """Holds what lets only one of a runbook run, whatever connection it is by.

    Raises:
        HeldError: it runs now.
    """
    of = hashlib.sha256(os.path.normcase(runbook.resolve()).encode("utf-8")).hexdigest()
    return hold(folder / f"{of[:32]}.lock", "it is running now: ask when it ends")


def _run(command: list[str], where: Path, ran: list[dict[str, Any]]) -> Outcome:
    line: dict[str, Any] = {"command": subprocess.list2cmdline(command)}
    ran.append(line)
    began, said = time.monotonic(), Path.cwd() / "said"
    with open(said, "wb") as output:
        process = subprocess.Popen(
            tied(command),
            cwd=where,
            # Else Python writes on Windows with the letters of its code page.
            env=os.environ | {"PYTHONIOENCODING": "utf-8"},
            stdin=subprocess.PIPE,
            stdout=output,
            stderr=subprocess.STDOUT,
            **own_group(),
        )
        try:
            seconds = limit.left()
            code = process.wait(seconds)
        except subprocess.TimeoutExpired:
            code = None
        finally:
            # Closing it stops the script, with all that it started.
            process.stdin.close()
            with contextlib.suppress(subprocess.TimeoutExpired):
                process.wait(_STOP_SECONDS)
    line["seconds"] = round(time.monotonic() - began, 3)
    with open(said, "rb") as output:
        data = output.read(MAX_ANSWER_BYTES)
    text = data.decode("utf-8", "replace").replace("\r\n", "\n")
    whole = cli.SIGNATURE.sub(rf"\1{HIDDEN}", _TOKEN.sub(HIDDEN, text))
    text = beginning(whole, MAX_BYTES) or None
    is_cut = (
        "" if text == (whole or None) else "only the beginning of what it said fits"
    )
    if code is None:
        why = "it did not end in its time, so it was stopped. Look at what it had done"
        return Outcome("may have been applied", _and(why, is_cut), text, ran)
    line["exit"] = code
    if code:
        why = (
            f"it ended with the code {code}. What it had done until then stays: look"
            " before asking again"
        )
        return Outcome("failed", _and(why, is_cut), text, ran)
    return Outcome("done", is_cut or None, text, ran)


def _and(why: str, more: str) -> str:
    return f"{why}. Besides, {more}" if more else why
