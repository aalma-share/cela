"""What the process of a request has run, for the activity: each thing as it was run.

The page shows it as "Ran here", and there the owner looks for the real command: the one
that this machine ran, and never what the agent asked for said again. Nothing of it is
left out but a password or a token, in whose place there is HIDDEN.

A type that starts a program writes down its whole line in the `ran` of its Outcome. One
that goes by a driver says each call here, and the process apart adds them.
"""

import contextlib
import time
from collections.abc import Iterator
from typing import Any

HIDDEN = "***"
# What Python writes as it was given. Of anything else only what it is can be said.
_AS_IT_IS = (str, bytes, int, float, dict, list, tuple, type(None))
_ran: list[dict[str, Any]] = []


@contextlib.contextmanager
def noted(command: str) -> Iterator[None]:
    """Writes down what runs inside, before it does, so what fails is there too."""
    line: dict[str, Any] = {"command": command.strip()}
    _ran.append(line)
    began = time.monotonic()
    try:
        yield
        # Only of what went well: of the rest, how the request ended says it.
        line["exit"] = 0
    finally:
        line["seconds"] = round(time.monotonic() - began, 3)


def call(name: str, *given: Any, secret: tuple[str, ...] = (), **named: Any) -> str:
    """Returns how a call is written in Python.

    Args:
        name: what is called.
        *given: what it is given by its place.
        secret: the names of what is not shown.
        **named: what it is given by its name.
    """
    each = [_written(value) for value in given]
    each += [
        f"{key}={HIDDEN if key in secret else _written(value)}"
        for key, value in named.items()
    ]
    return f"{name}({', '.join(each)})"


def _written(value: Any) -> str:
    return repr(value) if isinstance(value, _AS_IT_IS) else f"<{type(value).__name__}>"


def taken() -> list[dict[str, Any]]:
    """Returns what was written down, and leaves nothing of it for the next one."""
    lines = _ran.copy()
    _ran.clear()
    return lines
