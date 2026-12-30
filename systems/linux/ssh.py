"""Reaches a server by SSH, with one key and nothing else of this machine's.

It is the machine's own program. It asks nothing, reads no settings file, offers no
other key, and goes only to a server whose own key this machine already knows: the one
that the owner accepted when they first went there in a terminal. Nothing is written in
`.ssh`.
"""

import os
import re
import secrets
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from base import limit
from base.processes import no_window
from systems.linux.check import Pipeline
from systems.linux.script import script

# What is left of a request's time for ssh to go there and to come back. The server
# stops it by itself before that.
_TO_GO_SECONDS = 15
# How much it may bring. The end of it is cut on the server.
MOST_BYTES = 50 * 1024
_CONNECTS_IN = 20
_OPTIONS = (
    *("-F", "none", "-T", "-a", "-x"),
    *("-o", "BatchMode=yes"),
    *("-o", "IdentitiesOnly=yes"),
    *("-o", "IdentityAgent=none"),
    *("-o", "PreferredAuthentications=publickey"),
    *("-o", "StrictHostKeyChecking=yes"),
    *("-o", "UpdateHostKeys=no"),
    *("-o", "ClearAllForwardings=yes"),
    *("-o", f"ConnectTimeout={_CONNECTS_IN}"),
    # So that a connection that has died is known before the time is over.
    *("-o", "ServerAliveInterval=10", "-o", "ServerAliveCountMax=3"),
    *("-o", "LogLevel=ERROR"),
)
# What the server runs, whatever is asked: a shell with none of the account's settings,
# which reads what to do by its standard input. It gives way to the work of the server,
# and is stopped there, with all that it started, also if this machine goes away.
_KEPT = ("HOME", "USER", "LOGNAME", "XDG_RUNTIME_DIR")
_REMOTE = (
    "exec env -i "
    + " ".join(f'{name}="${name}"' for name in _KEPT)
    + " PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
    + " LC_ALL=C.UTF-8 COLUMNS=200 SYSTEMD_COLORS=0"
    + " nice -n 10 timeout -k 5 {} bash --noprofile --norc -s"
)
_MOST_SAID = 1000
# How many statuses there are for what stopped it for its time: by asking, or by force.
_TIMED_OUT = (124, 137)


class NotReachedError(Exception):
    """The server did not let it in, or was not there.

    Attributes:
        ran: what was run to go there, for the activity, if anything was.
    """

    def __init__(self, why: str, ran: list[dict[str, Any]] | None = None) -> None:
        super().__init__(why)
        self.ran = ran or []


@dataclass
class Ran:
    """What a request left.

    Attributes:
        text: what it brought.
        cut: whether there was more.
        ended: how each of the commands of each pipeline ended, by its number. One that
            did not have to run is not there.
        refused: why the server itself did not go on, and with which file, or None.
        said: what the commands said of their errors.
        whole: whether all of it was gone through.
        timed_out: whether it was stopped for its time.
        had: how long the server let it run.
        written: what this machine ran and how that ended, for the activity.
    """

    text: str
    cut: bool
    ended: dict[int, list[int]] = field(default_factory=dict)
    refused: tuple[str, str] | None = None
    said: str = ""
    whole: bool = False
    timed_out: bool = False
    had: int = 0
    written: list[dict[str, Any]] = field(default_factory=list)


def program() -> str:
    """Returns the path of ssh on this machine.

    Raises:
        NotReachedError: it has none.
    """
    if sys.platform == "win32":
        # Git has one of its own, which reads the paths of Windows its own way.
        windows = Path(os.environ.get("SYSTEMROOT", r"C:\Windows"))
        own = windows / "System32" / "OpenSSH" / "ssh.exe"
        if own.is_file():
            return str(own)
    found = shutil.which("ssh")
    if found is None:
        raise NotReachedError("this machine has no ssh: it is a feature of Windows")
    return found


def run(pipelines: list[Pipeline], settings: dict[str, Any]) -> Ran:
    """Runs what passed the check on the server, and returns what it left.

    Raises:
        NotReachedError: it could not be reached.
    """
    if not Path(settings["key"]).is_file():
        raise NotReachedError(
            f"there is no file {settings['key']} on this machine, which is the key"
            " of this connection"
        )
    token = secrets.token_hex(8)
    host, _, port = settings["server"].partition(":")
    where = ["-p", port or "22", "-l", settings["user"], "-i", settings["key"]]
    began, had = time.monotonic(), limit.left(_TO_GO_SECONDS)
    command = [program(), *_OPTIONS, *where, "--", host, _REMOTE.format(had)]
    # One more, so that it is known whether there was more.
    given = script(pipelines, token, MOST_BYTES + 1)
    try:
        ended = subprocess.run(
            command,
            input=given,
            capture_output=True,
            check=False,
            **no_window(),
        )
    except OSError as exc:
        why = exc.strerror or exc
        raise NotReachedError(f"ssh could not be started: {why}") from None
    errors = ended.stderr.decode("utf-8", "replace")
    timed_out = ended.returncode in _TIMED_OUT
    seconds = round(time.monotonic() - began, 3)
    # As Windows is given it, with all that goes by its standard input after it.
    said = given.decode("utf-8", "surrogatepass")
    line = f"{subprocess.list2cmdline(command)} <<'EOF'\n{said}EOF"
    written = [{"command": line, "exit": ended.returncode, "seconds": seconds}]
    if token not in errors and not timed_out:
        raise NotReachedError(_why_not(ended.returncode, errors, settings), written)
    ran = _read(ended.stdout, errors, token)
    ran.written, ran.timed_out, ran.had = written, timed_out, had
    return ran


def _read(output: bytes, errors: str, token: str) -> Ran:
    """Returns what came, with what the script itself said apart from the rest."""
    # What there was before is of the account's own settings.
    output = output.partition(f"{token} began\n".encode())[2]
    text = output[:MOST_BYTES].decode("utf-8", "replace")
    ran = Ran(text, len(output) > MOST_BYTES)
    said = []
    for line in errors.splitlines():
        before, found, told = line.partition(f"{token} ")
        if not found:
            said.append(line)
            continue
        said += [before] if before else []
        what, _, rest = told.partition(" ")
        if what == "began":
            # What there was before is of ssh and of the server's greeting.
            said = []
            continue
        if what == "all":
            ran.whole = True
            continue
        first, _, rest = rest.partition(" ")
        if what == "no":
            ran.refused = (first, rest)
        else:
            ran.ended[int(first)] = [int(x) for x in rest.split()]
    ran.said = _short(said)
    return ran


def _short(said: list[str]) -> str:
    """Returns what the commands said of their errors, the last of it if it is long."""
    # bash says the line of the script, which the agent did not write.
    lines = [re.sub(r"^bash: line \d+: ", "", x).strip() for x in said]
    text = "; ".join(dict.fromkeys(x for x in lines if x))
    return text if len(text) <= _MOST_SAID else f"…{text[-_MOST_SAID:]}"


def _why_not(status: int, errors: str, settings: dict[str, Any]) -> str:
    """Returns why the server was not reached, and what the owner does about it."""
    host, _, port = settings["server"].partition(":")
    apart = f" -p {port}" if port else ""
    command = f'ssh{apart} -i "{settings["key"]}" {settings["user"]}@{host}'
    # As ssh writes it in its list of the servers it knows.
    name = f'"[{host}]:{port}"' if port not in ("", "22") else host
    known = {
        "HOST IDENTIFICATION HAS CHANGED": (
            "the server does not show the key that this machine knows it by, so nothing"
            " was sent: it was made again, or it is another one. If the owner knows"
            f" why, they run ssh-keygen -R {name} on this machine, and then"
            f" {command}"
        ),
        "host key is known": (
            "this machine does not know that server yet, so nothing was sent. The owner"
            f" goes there once in a terminal of this machine, with {command}, and"
            " answers yes if the key it shows is the server's"
        ),
        "UNPROTECTED PRIVATE KEY": (
            "ssh does not use the key, since other accounts of this machine may"
            " read its file: the owner leaves it for their own account alone"
        ),
        "Permission denied": (
            "the server does not take that key for that user. If the key has a"
            " passphrase, it cannot be used here"
        ),
    }
    for sign, why in known.items():
        if sign in errors:
            return why
    # So does the ssh of Windows when nobody answers, but not only then.
    nobody = (
        f"it did not say why. It may be that nobody answers at {settings['server']}"
    )
    said = _short(errors.splitlines()) or nobody
    return f"the server was not reached, and ssh ended with {status}: {said}"
