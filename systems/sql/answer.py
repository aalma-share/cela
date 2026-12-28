"""What a read of a database brought, as the text of its answer.

One line for the names of the columns, one of dashes, and one for each row.
"""

import json
import struct
from collections.abc import Iterable
from decimal import Decimal
from typing import Any

from base.request import MAX_ANSWER_BYTES
from base.systems import Outcome

# How many rows come when the request does not say, and how many it may ask for.
ROWS = 200
MOST_ROWS = 5000
# What to do in the place of asking for more.
INSTEAD = (
    "filter, count or group, and if all of the data is needed, give the person the"
    " script that takes it out, for them to run"
)
# What fits in an answer, less what the answer adds to it.
MAX_BYTES = MAX_ANSWER_BYTES - 64 * 1024
# So that no value can look like a row of its own, or like another column.
_ESCAPES = str.maketrans(
    {"\\": "\\\\", "\n": "\\n", "\r": "\\r", "\t": "\\t", "|": "\\|"}
)


class NotReachedError(Exception):
    """The server was not reached, or did not let in. It carries what to say."""


def brought(parts: Iterable[tuple[list[str], Iterable[Any]]], most: int) -> Outcome:
    """Returns the answer with the rows there are, up to how many were asked for.

    Args:
        parts: the columns and the rows of each table it brought. A row is read when
            its turn comes, so that no more are read than fit.
        most: how many rows were asked for, of each one.
    """
    lines: list[str] = []
    count, left, why, value = 0, MAX_BYTES, None, None
    for columns, rows in parts:
        head = [*([""] if lines else []), _line(columns), "---"]
        left -= sum(map(size, head))
        if left < 0:
            why = "its columns alone do not fit in an answer: ask for fewer"
            ended = "done" if lines else "failed"
            return Outcome(ended, why, "\n".join(lines) or None, rows=count)
        lines += head
        for at, row in enumerate(rows):
            if at == most:
                why = only_first(most, "rows")
                break
            line = _line(row)
            left -= size(line)
            if left < 0:
                why = (
                    f"only the first {count} rows, since no more fit in an answer: ask"
                    " for fewer columns, or for a part of them"
                )
                if not count:
                    why = "only the beginning of one row, since no more of it fits"
                    lines.append(beginning(line, left + size(line)))
                    count = 1
                return Outcome("done", why, "\n".join(lines), rows=count)
            lines.append(line)
            count, value = count + 1, row[0]
    if count == 1 and len(lines) == 3 and value is not None and "|" not in lines[0]:
        # One value alone, such as the code of a view, goes as it is.
        lines[-1] = text(value)
    if not lines:
        why = "it went well and brought no table"
    return Outcome("done", why, "\n".join(lines) or None, rows=count)


def only_first(most: int, what: str) -> str:
    """Says that there were more than were asked for, and how to have them."""
    if most < MOST_ROWS:
        return f"only the first {most} {what}: --rows with more brings more"
    return f"only the first {most} {what}, the most that come: {INSTEAD}"


def joined(pieces: Iterable[str | None]) -> Outcome:
    """Returns the answer of one long text that came by pieces, with no columns."""
    whole, left = [], MAX_BYTES
    for piece in pieces:
        left -= size(piece or "")
        if left < 0:
            why = "only its beginning, since no more fits in an answer"
            return Outcome("done", why, "".join(whole))
        whole.append(piece or "")
    return Outcome("done", text="".join(whole))


def text(value: object) -> str:
    """Returns a value as it is read: the way the database would show it."""
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return str(int(value))
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, (bytes, bytearray, memoryview)):
        return f"0x{bytes(value).hex()}"
    return str(value)


def real(value: float | None) -> float | None:
    """Returns a number of 32 bits with the digits it has, not those of one of 64."""
    if value is None:
        return None
    for digits in range(6, 10):
        short = float(f"{value:.{digits}g}")
        if struct.pack("f", short) == struct.pack("f", value):
            return short
    return value


def beginning(line: str, room: int) -> str:
    """Returns as much of a line as fits in the bytes that are left."""
    while line and size(line) > room:
        line = line[: len(line) * 3 // 4]
    return line


def size(line: str) -> int:
    """Returns the bytes of a line as an answer carries it."""
    # A letter with an accent takes six.
    return len(json.dumps(line)) + 2


def _line(values: Iterable[Any]) -> str:
    return " | ".join(text(value).translate(_ESCAPES) for value in values)
