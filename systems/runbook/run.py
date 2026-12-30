"""Runs a runbook that the owner approved, with the connection that it works with.

It runs from a copy that has its own files and no other, made of what was read when its
fingerprint was looked at. The script signs in by itself, with the owner's `az login`:
Cela gives it a server and a database, and never a password nor a token.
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
from systems.azure import cli, session
from systems.azure.session import NotSignedInError
from systems.azuresql.run import token_subscription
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
            given = _given(settings["uses"], ran)
            # Last, since its program runs where it is: it has the least time to change.
            runbook = asked(request, settings)
            where = runbook.copy_to(Path.cwd() / "runbook")
            command = [str(runbook.program), *runbook.words, *request["args"]]
            return _run(command, where, given, ran)
    except (RefusedError, NotSignedInError, HeldError) as exc:
        return Outcome("refused", str(exc), ran=ran)
    except cli.NotThereError as exc:
        return Outcome("failed", str(exc), ran=ran)


def test(settings: dict[str, Any]) -> Outcome:
    """Says whether it could run, and runs nothing of it."""
    ran: list[dict[str, Any]] = []
    try:
        approved(settings)
        given = _given(settings["uses"], ran)
    except (RefusedError, NotSignedInError, cli.NotThereError) as exc:
        return Outcome("failed", str(exc), ran=ran)
    said = (
        "It is as you approved it. Nothing of it was run.\n"
        f"It would work with {given['CELA_DATABASE']}, in {given['CELA_SERVER']},"
        f" as {settings['uses']['signs_in_as']}"
    )
    return Outcome("done", text=said, ran=ran)


def _alone(folder: Path, runbook: Path) -> Any:
    """Holds what lets only one of a runbook run, whatever connection it is by.

    Raises:
        HeldError: it runs now.
    """
    of = hashlib.sha256(os.path.normcase(runbook.resolve()).encode("utf-8")).hexdigest()
    return hold(folder / f"{of[:32]}.lock", "it is running now: ask when it ends")


def _given(uses: dict[str, Any], ran: list[dict[str, Any]]) -> dict[str, str]:
    """Returns what the script is told, once the right account is the one signed in.

    Raises:
        NotSignedInError: it is not.
        NotThereError: there is no Azure CLI.
    """
    accounts = session.only(uses["signs_in_as"], ran)
    return {
        "CELA_SERVER": uses["server"],
        "CELA_DATABASE": uses["database"],
        # Whose token to ask for: the one chosen in the terminal may be of another.
        "CELA_SUBSCRIPTION": token_subscription(accounts, uses["subscription"]),
        # Else Python writes on Windows with the letters of its code page.
        "PYTHONIOENCODING": "utf-8",
    }


def _run(
    command: list[str], where: Path, given: dict[str, str], ran: list[dict[str, Any]]
) -> Outcome:
    line: dict[str, Any] = {"command": subprocess.list2cmdline(command)}
    ran.append(line)
    began, said = time.monotonic(), Path.cwd() / "said"
    with open(said, "wb") as output:
        process = subprocess.Popen(
            tied(command),
            cwd=where,
            env=os.environ | given,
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
