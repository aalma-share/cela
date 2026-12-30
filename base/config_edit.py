"""Changes one connection in its file, and leaves the rest of the file as it was.

Only the page does it. What a change replaced is kept in `config/before/`.
"""

import hashlib
import re
import tomllib
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from base import files
from base.config import (
    ConfigError,
    Connection,
    connections_file,
    connections_in,
    read_connections,
    toml_text,
)
from base.folders import Folders
from base.systems import systems

_HEADER = re.compile(r"\s*\[\[\s*connection\s*\]\]\s*(#.*)?")


@dataclass(frozen=True)
class Seen:
    """A connection file as it was when it was read.

    Attributes:
        data: its bytes, or None when it was not there.
    """

    data: bytes | None

    def mark(self) -> str:
        """Returns what tells these bytes from any others."""
        return "" if self.data is None else hashlib.sha256(self.data).hexdigest()


def see(folders: Folders, kind: str) -> Seen:
    """Reads the file of a type's connections, as it is now.

    Raises:
        ConfigError: it cannot be read.
    """
    path = connections_file(folders, kind)
    try:
        return Seen(files.read(path))
    except FileNotFoundError:
        return Seen(None)
    except OSError as exc:
        raise ConfigError(f"{path} cannot be read: {exc.strerror or exc}") from None


def save(
    folders: Folders, kind: str, name: str | None, value: dict[str, Any], mark: str
) -> Connection:
    """Writes one connection in its file, in place of the one there was or at the end.

    Args:
        kind: its type of system.
        name: the connection's name until now; None for a new one.
        value: what it will say, by the keys of the file.
        mark: the file's mark when the page read it.

    Returns:
        The connection, as it is from now on.

    Raises:
        ConfigError: what it would say has a mistake, or the file could not be written.
        ChangedError: somebody changed the file since the page read it.
    """
    seen = see(folders, kind)
    path = connections_file(folders, kind)
    if seen.mark() != mark:
        raise files.ChangedError(
            f"{path.name} changed since the page read it, so nothing was saved: go back"
            " to the connection, and change it as it is now"
        )
    text = _text(seen, path)
    before = _read(text, kind)
    new_text = _with(text, list(before), name, value, path)
    after = _read(new_text, kind)
    # Nothing but this connection may change, whatever was in the file.
    others = {key: kept for key, kept in before.items() if key != name}
    changed = [key for key in after if key not in others]
    if len(changed) != 1 or {k: after[k] for k in others if k in after} != others:
        raise ConfigError(f"{path.name} is written in a way that only you can change")
    _refuse_a_name_of_another_file(folders, kind, changed[0])
    _write(folders, path, new_text, seen)
    return after[changed[0]]


def _text(seen: Seen, path: Path) -> str:
    try:
        return (seen.data or b"").removeprefix(b"\xef\xbb\xbf").decode("utf-8")
    except UnicodeDecodeError:
        raise ConfigError(f"{path.name} is not UTF-8: save it as UTF-8") from None


def _read(text: str, kind: str) -> dict[str, Connection]:
    try:
        return connections_in(tomllib.loads(text), kind)
    except tomllib.TOMLDecodeError:
        raise ConfigError(f"{kind}.toml has a mistake: correct it by hand") from None


def _with(
    text: str, names: list[str], name: str | None, value: dict[str, Any], path: Path
) -> str:
    """Returns the file's text with one connection replaced, or added at its end."""
    end = "\r\n" if "\r\n" in text else "\n"
    block = end.join(["[[connection]]", *_lines(value)]) + end
    lines = text.splitlines(keepends=True)
    if name is None:
        if text and not text.endswith("\n"):
            text += end
        return text + (end if text else "") + block
    starts = [at for at, line in enumerate(lines) if _HEADER.fullmatch(line.strip())]
    if name not in names or len(starts) != len(names):
        raise ConfigError(f"{path.name} is written in a way that only you can change")
    number = names.index(name)
    first = starts[number]
    last = starts[number + 1] if number + 1 < len(starts) else len(lines)
    # The blank lines and the comments before the next one are most likely its own.
    while last > first + 1 and lines[last - 1].strip()[:1] in ("", "#"):
        last -= 1
    return "".join(lines[:first]) + block + "".join(lines[last:])


def _lines(value: dict[str, Any]) -> list[str]:
    lines = []
    for key, given in value.items():
        if isinstance(given, bool):
            shown = "true" if given else "false"
        elif isinstance(given, (list, tuple)):
            shown = f"[{', '.join(toml_text(str(each)) for each in given)}]"
        else:
            shown = toml_text(str(given))
        lines.append(f"{key} = {shown}")
    return lines


def connection_text(value: dict[str, Any]) -> str:
    """Returns a connection as its file has it, for the page to show."""
    return "\n".join(["[[connection]]", *_lines(value)])


def written(connection: Connection) -> dict[str, Any]:
    """Returns what a connection says by the keys of its file, with nothing empty."""
    value = {
        "name": connection.name,
        # In a type with none, it is the one of the connection that it works with.
        "environment": connection.environment
        if systems()[connection.type].environment
        else None,
        "about": connection.about,
        **connection.settings,
        "allow": list(connection.allow),
        "paused": connection.paused,
    }
    return {
        key: given for key, given in value.items() if given not in (None, [], False)
    }


def _refuse_a_name_of_another_file(folders: Folders, kind: str, name: str) -> None:
    for other in read_connections(folders).found.values():
        if other.type != kind and other.name.lower() == name.lower():
            raise ConfigError(f"there is already a connection called {other.name}")


def _write(folders: Folders, path: Path, text: str, seen: Seen) -> None:
    now = datetime.now()
    kept = folders.before / f"{now:%Y-%m-%d}" / f"{now:%H%M%S.%f}-{path.name}"
    try:
        if seen.data is not None:
            files.write_new(kept, seen.data)
        files.write_over(path, text.encode("utf-8"), seen.data)
    except OSError as exc:
        raise ConfigError(f"{path} cannot be written: {exc.strerror or exc}") from None
