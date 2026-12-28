"""The request and the answer: their fields, their id, and how each is written down."""

import json
import re
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

FORMAT = 1
# More than any statement needs, and little enough to be written down whole.
MAX_REQUEST_BYTES = 1024 * 1024
# Each answer is held in memory and kept on the disk: this is for the few rows that have
# a huge text each. What is asked for usually is held by its number of rows.
MAX_ANSWER_BYTES = 50 * 1024 * 1024

NAME = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,63}")
OUTCOMES = (
    "done",
    "refused",
    "failed",
    "interrupted",
    "undone",
    "may have been applied",
)

_ID = re.compile(r"r-([0-9]{8}T[0-9]{6})-[0-9a-f]{8}")
_ID_TIME = "%Y%m%dT%H%M%S"
_ANSWER_FIELDS = {"format", "id", "outcome", "why", "text"}


class UnreadableError(Exception):
    """What is on the disk is not an answer."""


@dataclass(frozen=True)
class Request:
    """What the agent asks.

    Attributes:
        kind: `ask`, or `list`.
        args: what follows the name in the command, as it was written.
        connection: the connection's name, or None for a list.
        file: the text of the file given with --file, or None.
        seconds: how long it may take, or None when it was not said.
    """

    id: str
    kind: str
    args: tuple[str, ...]
    connection: str | None = None
    file: str | None = None
    seconds: int | None = None

    def written(self) -> dict[str, Any]:
        """Returns it as the activity has it."""
        value = {"format": FORMAT, "id": self.id, "kind": self.kind}
        value["args"] = list(self.args)
        if self.kind == "ask":
            value |= {"connection": self.connection, "file": self.file}
            value["seconds"] = self.seconds
        return value


@dataclass(frozen=True)
class Answer:
    """How a request ended, and what it brought."""

    id: str
    outcome: str
    why: str | None = None
    text: str | None = None


def new_id(now: datetime) -> str:
    """Returns a new id, which begins with its date and time."""
    return f"r-{now.astimezone(UTC):{_ID_TIME}}-{secrets.token_hex(4)}"


def id_time(text: str) -> datetime | None:
    """Returns the time an id begins with, or None when the text is not an id."""
    match = _ID.fullmatch(text)
    if match is None:
        return None
    try:
        return datetime.strptime(match.group(1), _ID_TIME).replace(tzinfo=UTC)
    except ValueError:
        return None


def answer_bytes(answer: Answer) -> bytes:
    """Returns the answer as it is kept on the disk."""
    if answer.outcome not in OUTCOMES:
        raise ValueError(f"{answer.outcome!r} is not an outcome")
    value = {"format": FORMAT, "id": answer.id, "outcome": answer.outcome}
    value |= {"why": _letters(answer.why), "text": _letters(answer.text)}
    return json.dumps(value).encode("ascii")


def _letters(text: str | None) -> str | None:
    """Returns a text with no half a letter, as what is cut in an emoji leaves.

    It could not be written as UTF-8.
    """
    if text is None:
        return None
    return text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")


def read_answer(data: bytes) -> Answer:
    """Reads an answer from the disk. No message quotes it.

    Raises:
        UnreadableError: it is not a well-formed answer.
    """
    try:
        value = json.loads(data)
    except (ValueError, RecursionError):
        raise UnreadableError("it is not JSON") from None
    if (
        not isinstance(value, dict)
        or set(value) != _ANSWER_FIELDS
        or value["format"] != FORMAT
        or not isinstance(value["id"], str)
        or value["outcome"] not in OUTCOMES
        or not isinstance(value["why"], str | None)
        or not isinstance(value["text"], str | None)
    ):
        raise UnreadableError("it does not have the fields of an answer")
    return Answer(value["id"], value["outcome"], value["why"], value["text"])
