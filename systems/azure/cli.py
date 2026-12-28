"""Starts the Azure CLI of this machine, with the owner's own session.

On Windows it is a batch file, and starting one makes cmd.exe read the arguments again,
where `& | < > ^ %` are syntax: an argument could start a second command that no check
has seen. So the CLI's own Python is started, as the batch file starts it.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# When a read finds a service that the subscription has not registered, the CLI does it
# by itself, which is a change. Told that it could not, it says so instead. And a group
# or a name that the owner saved as a default would narrow an answer with no sign of it.
# A command is of one class or the other, and the first keeps defaults of its own too.
_START = (
    "import runpy\n"
    "from azure.cli.core.commands import AzCliCommand\n"
    "from azure.mgmt.core import policies\n"
    "from knack.commands import CLICommand\n"
    "it = policies.ARMAutoResourceProviderRegistrationPolicy\n"
    "it._register_rp = lambda *_: False\n"
    "for kind in (AzCliCommand, CLICommand):\n"
    "    kind._resolve_default_value_from_config_file = lambda *_: None\n"
    "runpy.run_module('azure.cli', run_name='__main__')"
)
_SETTINGS = {
    # Missing an extension, which is code, it would install it without asking.
    "AZURE_EXTENSION_USE_DYNAMIC_INSTALL": "no",
    # Sent by a process of its own, which would go on after the command ends.
    "AZURE_CORE_COLLECT_TELEMETRY": "no",
    # If the owner has it upgrade itself, it would do so after a read.
    "AZURE_AUTO-UPGRADE_ENABLE": "no",
    # The owner may have chosen a table, which leaves out most of an answer.
    "AZURE_CORE_OUTPUT": "json",
    # What its batch file says of how it was installed.
    "AZ_INSTALLER": "MSI",
}
_MAX_SAID = 1000
_SIGNATURE = re.compile(r"(sig=)[^&\s\"']*", re.IGNORECASE)
# The id of a resource, or what has the length and the characters of a key or a token.
_LONG = re.compile(
    r"/subscriptions/[\w./()-]+|(?:(?!/subscriptions/)[A-Za-z0-9+/=_%-]){40,}"
)
# The name of a permission is as long, and is what the owner needs to know.
_PERMISSION = re.compile(r"[A-Za-z]+(?:/[A-Za-z]+)+")


class NotThereError(Exception):
    """The Azure CLI is not on this machine as its installer leaves it."""


@dataclass(frozen=True)
class Ran:
    """What one command left.

    Attributes:
        code: its exit code, 0 when it went well.
        text: what it answered.
        said: why it did not go well, with no credential; empty when it says nothing.
        sign_in: whether it says to run az login.
        line: what is written down of it.
    """

    code: int
    text: str
    said: str
    sign_in: bool
    line: dict[str, Any]


def program() -> list[str]:
    """Returns what starts the CLI, to which a command's arguments are added.

    Raises:
        NotThereError: it is not there.
    """
    if sys.platform != "win32":
        found = shutil.which("az")
        if found is None:
            raise NotThereError("the Azure CLI, az, is not on this machine")
        return [found]
    found = shutil.which("az.cmd")
    if found is None:
        raise NotThereError("the Azure CLI, az, is not on this machine's path")
    python = Path(found).absolute().parent.parent / "python.exe"
    if not python.is_file():
        raise NotThereError(f"{found} has no Python of its own in {python.parent}")
    # Isolated as in the batch file, and with every letter of what it answers.
    return [str(python), "-X", "utf8", "-IBc", _START]


def run(args: list[str], more: dict[str, str] | None = None) -> Ran:
    """Runs one command, for as long as it takes: whoever started this process ends it.

    Args:
        args: what follows `az`.
        more: what else goes in its environment.

    Raises:
        NotThereError: the CLI is not there, or could not be started.
    """
    command = [*program(), *args]
    began = time.monotonic()
    try:
        ended = subprocess.run(
            command,
            env=os.environ | _SETTINGS | (more or {}),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=False,
        )
    except OSError as exc:
        raise NotThereError(
            f"the Azure CLI could not be started: {exc.strerror or exc}"
        ) from None
    line = {
        "command": " ".join(["az", *(_shown(arg) for arg in args)]),
        "exit": ended.returncode,
        "seconds": round(time.monotonic() - began, 3),
    }
    errors = _text(ended.stderr)
    # The CLI says it in lines of advice, which are not its errors and are left out.
    sign_in = "az login" in errors
    return Ran(ended.returncode, _text(ended.stdout), _said(errors), sign_in, line)


def _shown(arg: str) -> str:
    return arg if re.fullmatch(r"[\w./:@=-]+", arg) else json.dumps(arg)


def _text(data: bytes) -> str:
    # What it prints of a file that has Windows' own line endings ends in \r\r\n there.
    return re.sub(r"\r{1,2}\n", "\n", data.decode("utf-8", errors="replace"))


def _said(errors: str) -> str:
    """Returns the CLI's errors, or the last thing it said, with no credential in it."""
    lines = [line.strip() for line in errors.splitlines() if line.strip()]
    wrong = " ".join(line for line in lines if line.startswith("ERROR:"))
    said = _SIGNATURE.sub(r"\1[taken out]", wrong or " ".join(lines[-1:]))
    said = _LONG.sub(_without_credentials, said)
    return said if len(said) <= _MAX_SAID else f"{said[:_MAX_SAID]}…"


def _without_credentials(found: re.Match[str]) -> str:
    stays = found[0].startswith("/subscriptions/") or _PERMISSION.fullmatch(found[0])
    return found[0] if stays else "[taken out]"
