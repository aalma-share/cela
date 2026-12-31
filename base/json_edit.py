"""Changes the texts of a list in a JSON file, and leaves the rest as it was written.

Written again whole, a file that its owner laid out by hand would be laid out another
way, and what changed would be lost among the rest.
"""

import json
import re
from dataclasses import dataclass
from typing import Any

_SPACE = re.compile(r"[ \t\r\n]*")
_INDENT = re.compile(r"[ \t]*")
_DECODER = json.JSONDecoder()


@dataclass(frozen=True)
class _Part:
    """One member of an object, or one item of a list, and where it is in the text."""

    key: str | None
    start: int
    value: int
    end: int


def add(text: str, keys: tuple[str, ...], items: list[str]) -> str:
    """Returns the text with these items at the end of the list that is under the keys.

    Args:
        text: a JSON object, which is known to be right.
        keys: the way to the list. What is missing of it is made.
        items: what is added.
    """
    at = _skip(text, 0)
    for place, key in enumerate(keys):
        found = [part for part in _parts(text, at)[0] if part.key == key]
        if not found:
            value: Any = items
            for missing in reversed(keys[place + 1 :]):
                value = {missing: value}
            return _add(text, at, [(key, value)])
        at = found[0].value
    return _add(text, at, [(None, item) for item in items])


def take(text: str, keys: tuple[str, ...], items: list[str]) -> str:
    """Returns the text without these items in the list that is under the keys."""
    at = _skip(text, 0)
    for key in keys:
        at = next(part.value for part in _parts(text, at)[0] if part.key == key)
    while True:
        parts, end = _parts(text, at)
        places = [
            place
            for place, part in enumerate(parts)
            if json.loads(text[part.value : part.end]) in items
        ]
        if not places:
            return text
        place = places[0]
        part = parts[place]
        before = parts[place - 1] if place else None
        after = parts[place + 1] if place + 1 < len(parts) else None
        if before and (not after or "\n" not in text[before.end : part.start]):
            text = text[: before.end] + text[part.end :]
        elif after:
            text = text[: part.start] + text[after.start :]
        else:
            text = text[: at + 1] + text[end:]


def _skip(text: str, at: int) -> int:
    return _SPACE.match(text, at).end()


def _parts(text: str, at: int) -> tuple[list[_Part], int]:
    """Returns what the object or the list that begins there has, and where it ends."""
    is_object = text[at] == "{"
    found = []
    at = _skip(text, at + 1)
    while text[at] not in "}]":
        start, key = at, None
        if is_object:
            key, at = _DECODER.raw_decode(text, at)
            # Over the colon.
            at = _skip(text, _skip(text, at) + 1)
        value = at
        _, at = _DECODER.raw_decode(text, at)
        found.append(_Part(key, start, value, at))
        at = _skip(text, at)
        if text[at] == ",":
            at = _skip(text, at + 1)
    return found, at


def _add(text: str, at: int, members: list[tuple[str | None, Any]]) -> str:
    """Puts members at the end of the object or the list that begins there."""
    parts, end = _parts(text, at)
    if parts and "\n" not in text[at : parts[-1].start]:
        # All in one line, and so it stays.
        more = "".join(f", {_written(*member)}" for member in members)
        return text[: parts[-1].end] + more + text[parts[-1].end :]
    line = "\r\n" if "\r\n" in text else "\n"
    unit = _unit(text)
    own = _indent(text, at)
    inner = _indent(text, parts[-1].start) if parts else own + unit
    shown = [_written(*member, unit).replace("\n", line + inner) for member in members]
    more = f",{line}{inner}".join(shown)
    if parts:
        last = parts[-1].end
        return f"{text[:last]},{line}{inner}{more}{text[last:]}"
    return f"{text[: at + 1]}{line}{inner}{more}{line}{own}{text[end:]}"


def _written(key: str | None, value: Any, unit: str | None = None) -> str:
    shown = json.dumps(value, ensure_ascii=False, indent=unit)
    return shown if key is None else f"{json.dumps(key)}: {shown}"


def _indent(text: str, at: int) -> str:
    """Returns the blanks that begin the line of a place."""
    return _INDENT.match(text, text.rfind("\n", 0, at) + 1).group()


def _unit(text: str) -> str:
    """Returns the blanks of one level, as the file has them."""
    parts, _ = _parts(text, _skip(text, 0))
    return (parts and _indent(text, parts[0].start)) or "  "
