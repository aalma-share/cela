"""A program started in a group of its own, so it is stopped with all it started."""

import contextlib
import os
import queue
import signal
import subprocess
import sys
import threading
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path
from typing import Any

from base.errors import CelaError

# So that Ctrl+C is heard on Windows, where a longer wait does not let it in.
_LOOK_SECONDS = 0.1
# What a clean environment has of this one: what Windows, Python and the makers' own
# tools need to start, and the machine's proxy and certificates.
_PASSED = {
    *("PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "HOME"),
    *("USERPROFILE", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "PROGRAMFILES"),
    *("HOMEDRIVE", "HOMEPATH", "USERNAME", "USERDOMAIN", "COMPUTERNAME", "LANG"),
    *("LC_ALL", "LC_CTYPE", "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY"),
    *("REQUESTS_CA_BUNDLE", "SSL_CERT_FILE"),
}
# Isolated, with only Cela's own code added to what Python finds.
_START = (
    "import sys; sys.path.insert(0, sys.argv[1]);"
    " from base.processes import run_tied; run_tied(sys.argv[2:])"
)
_START_GIVEN = (
    "import sys; sys.path.insert(0, sys.argv[1]);"
    " from base.processes import run_tied; run_tied(sys.argv[2:], given_a_line=True)"
)


class StepError(CelaError):
    """A step of an installation failed, or did not end in time."""


def clean_environment(temp: Path) -> dict[str, str]:
    """Returns an environment made from a list, where what is left goes to a folder."""
    passed = {
        name: value for name, value in os.environ.items() if name.upper() in _PASSED
    }
    if sys.platform == "win32":
        # Without it the ssh of Windows ends at once and does not say why, and the
        # program of an agent may start its commands without all that Windows sets.
        drive = os.environ.get("SYSTEMDRIVE", "C:")
        passed.setdefault("PROGRAMDATA", rf"{drive}\ProgramData")
    return passed | dict.fromkeys(("TEMP", "TMP", "TMPDIR"), str(temp))


def no_window() -> dict[str, Any]:
    """Returns what subprocess is given so the program opens no window on Windows."""
    if sys.platform == "win32":
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {}


def own_group() -> dict[str, Any]:
    """Returns what subprocess is given so the program starts a group of its own."""
    if sys.platform == "win32":
        flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
        return {"creationflags": flags}
    return {"start_new_session": True}


def stop_group(pid: int) -> None:
    """Stops a program started with own_group, by its number, and all it started."""
    if sys.platform == "win32":
        windows = os.environ.get("SYSTEMROOT", r"C:\Windows")
        taskkill = str(Path(windows, "System32", "taskkill.exe"))
        subprocess.run(
            [taskkill, "/T", "/F", "/PID", str(pid)],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=False,
            **no_window(),
        )
        return
    # PermissionError: on macOS, a group whose only process has just ended.
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(pid, signal.SIGKILL)


def tied(command: list[str], *, given_a_line: bool = False) -> list[str]:
    """Returns what runs a command that does not outlive whoever starts it.

    It is started with own_group and a pipe as its standard input. Closing that pipe, as
    the system does when whoever started it dies, stops the command and all it started.

    Args:
        command: what it runs.
        given_a_line: whether the first line of that pipe is for the command, as all of
            its own standard input. If not, the command has none.
    """
    here = str(Path(__file__).resolve().parent.parent)
    start = _START_GIVEN if given_a_line else _START
    return [sys.executable, "-I", "-c", start, here, *command]


def run_tied(command: list[str], *, given_a_line: bool = False) -> None:
    """Runs a command until it ends or the standard input does, and ends as it did."""
    given = subprocess.PIPE if given_a_line else subprocess.DEVNULL
    process = subprocess.Popen(command, stdin=given, **own_group())

    def stop_with_the_input() -> None:
        if given_a_line:
            line = sys.stdin.buffer.readline()
            # Half a line is not for it, and one that has ended already takes nothing.
            with contextlib.suppress(OSError), process.stdin:
                process.stdin.write(line if line.endswith(b"\n") else b"")
        sys.stdin.buffer.read(1)
        stop_group(process.pid)

    threading.Thread(target=stop_with_the_input, daemon=True).start()
    status = process.wait()
    # At once: the other thread still reads the standard input, and Python would wait.
    os._exit(status if 0 <= status < 256 else 1)


def run_told(
    command: list[str],
    folder: Path,
    environment: dict[str, str],
    say: Callable[[str], None],
    seconds: float,
) -> None:
    """Runs a step of an installation, and tells what it says as it says it.

    It is stopped if whoever started it dies: what it installs would be there while the
    page says that it is not.

    Raises:
        StepError: it failed, with the last thing it said, or did not end in time.
    """
    process = subprocess.Popen(
        tied(command),
        cwd=folder,
        env=environment,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        **own_group(),
    )
    lines: queue.SimpleQueue[bytes | None] = queue.SimpleQueue()
    threading.Thread(target=_read_lines, args=[process, lines], daemon=True).start()
    ends, last = time.monotonic() + seconds, deque([""], maxlen=1)
    try:
        while True:
            if time.monotonic() > ends:
                raise StepError("the install did not end in time, so it was stopped")
            with contextlib.suppress(queue.Empty):
                raw = lines.get(timeout=_LOOK_SECONDS)
                if raw is None:
                    break
                if line := raw.decode("utf-8", "replace").strip():
                    say(line)
                    last.append(line)
        status = process.wait()
    finally:
        process.stdin.close()
        process.wait()
    if status != 0:
        said = last[0].removeprefix("cela: ")
        raise StepError(said or f"the install ended with status {status}")


def _read_lines(process: subprocess.Popen, lines: queue.SimpleQueue) -> None:
    with process.stdout:
        for raw in process.stdout:
            lines.put(raw)
    lines.put(None)
