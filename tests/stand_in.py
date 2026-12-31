"""Runs `cela` in a process of its own, on a test's folder and never on a real install.

Its first argument is JSON: the `cela` folder, whether `stand_in_system` takes the
place of what runs a type, and, for a test of a cut, the step after which the process
kills itself.
"""

import json
import os
import signal
import sys
import webbrowser
from pathlib import Path

from base import activity, apart, carry, folders
from base.command import cli
from base.folders import Folders
from tests import stand_in_system


def main() -> int:
    """Puts the test's settings in place, and runs the command."""
    given = json.loads(sys.argv[1])
    # A shell that runs the tests in the background has them ignore Ctrl+C.
    signal.signal(signal.SIGINT, signal.default_int_handler)
    folders.here = lambda: Folders(Path(given["root"]))
    # The page's address is printed, for the test, and no browser is opened.
    webbrowser.open = lambda address: print(address, flush=True) or True
    if given.get("stand_in_system"):
        apart._START = stand_in_system.START
    cli._INPUT_SECONDS = given.get("input_seconds", cli._INPUT_SECONDS)
    die_after = given.get("die_after")
    if die_after == "the answer's file":
        _die_after(carry.files, "write_new", lambda *args: True)
    elif die_after == "the task":
        _die_when_it_waits()
    elif die_after:
        step = lambda *args: args[1] == die_after  # noqa: E731
        _die_after(activity.Activity, "write", step)
    return cli.main(sys.argv[2:])


def _die_after(owner: object, name: str, when: object) -> None:
    """Kills this process as soon as a function has done what it does."""
    real = getattr(owner, name)

    def then_die(*args: object, **more: object) -> object:
        result = real(*args, **more)
        if when(*args):
            _die()
        return result

    setattr(owner, name, then_die)


def _die_when_it_waits() -> None:
    """Kills this process once the process apart has said what it started."""
    real = apart._Output.wait

    def wait(self: apart._Output, what: object, ends: float) -> bool:
        if what is self.ended:
            other = folders.here().root / "other"
            while not other.exists() or not other.read_text(encoding="utf-8"):
                what.wait(0.02)
            _die()
        return real(self, what, ends)

    apart._Output.wait = wait


def _die() -> None:
    os.kill(os.getpid(), getattr(signal, "SIGKILL", signal.SIGTERM))


if __name__ == "__main__":
    sys.exit(main())
