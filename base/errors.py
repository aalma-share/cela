"""The refusal every check raises, and what a failure is told as."""

import traceback
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent


class CelaError(Exception):
    """Something could not be done. Its message is for the person, with no secret."""


class RefusedError(Exception):
    """A request that will not run. Its message goes back to the agent."""


def unforeseen(exc: BaseException) -> str:
    """Describes an exception nothing foresaw by its type and its place in Cela.

    Never by its message, which can quote what it choked on: a file, a key, an answer.
    """
    place = None
    for frame in traceback.extract_tb(exc.__traceback__):
        path = Path(frame.filename)
        if path.is_relative_to(_ROOT) and ".venv" not in path.parts:
            place = f"{path.relative_to(_ROOT).as_posix()}:{frame.lineno}"
    return f"unexpected {type(exc).__name__}" + (f" at {place}" if place else "")
