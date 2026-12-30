"""Reads what is in `config/`: `app.toml`, and one file of connections per type.

Config comes only from here. Nothing the agent sends reaches it.
"""

import re
import tomllib
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from base import files
from base.errors import CelaError
from base.folders import Folders
from base.request import NAME
from base.systems import Field, System, systems

# The part of the parser's message that quotes nothing of the file.
_PLACE = re.compile(r"\((at line \d+, column \d+|at end of document)\)$")
ENVIRONMENTS = ("dev", "uat", "pre", "prod")
_ESCAPES = {'"': '\\"', "\\": "\\\\"}


class ConfigError(CelaError):
    """A config file is missing or has a mistake."""


def read_toml(path: Path) -> dict[str, Any]:
    """Reads a TOML file written by hand. No message quotes it.

    Raises:
        FileNotFoundError: it is not there.
        ConfigError: it cannot be read, or is not TOML.
    """
    try:
        # An editor on Windows may put a byte-order mark before the text.
        text = files.read(path).removeprefix(b"\xef\xbb\xbf").decode("utf-8")
    except FileNotFoundError:
        raise
    except OSError as exc:
        raise ConfigError(f"{path} cannot be read: {exc.strerror or exc}") from None
    except UnicodeDecodeError:
        raise ConfigError(f"{path} is not UTF-8: save it as UTF-8") from None
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        place = _PLACE.search(str(exc))
        where = f" {place.group(1)}" if place else ""
        raise ConfigError(f"{path.name} has a mistake{where}") from None
    except (RecursionError, ValueError):
        raise ConfigError(f"{path.name} has a mistake") from None


def toml_text(value: str) -> str:
    """Returns a text as TOML writes it, such as a Windows path."""
    shown = (
        _ESCAPES.get(char)
        or (f"\\u{ord(char):04x}" if ord(char) < 0x20 or ord(char) == 0x7F else char)
        for char in value
    )
    return f'"{"".join(shown)}"'


def read_app(folders: Folders) -> str | None:
    """Returns whose systems these are, or None when it was not given.

    What a version of before kept there of its own is passed over.

    Raises:
        ConfigError: its file cannot be read, or the name is not one.
    """
    try:
        client = read_toml(folders.app_file).get("client")
    except FileNotFoundError:
        return None
    if client is not None and not _is_line(client):
        raise ConfigError(f"{folders.app_file}: client is a name")
    return client


@dataclass(frozen=True)
class Connection:
    """One system Cela reaches, as its file says.

    Attributes:
        type: the type of system, as in `systems/`.
        environment: dev, uat, pre or prod; None where it has none, or it is missing.
        allow: its exceptions.
        settings: what its type asks for besides. In a type whose owner approves what
            runs, also what they approved.
    """

    name: str
    type: str
    environment: str | None
    about: str | None
    allow: tuple[str, ...]
    paused: bool
    settings: dict[str, Any]


@dataclass(frozen=True)
class Connections:
    """What the connection files say at one moment.

    Attributes:
        found: the connections that can be read, by their name.
        mistakes: each file that has one, by its name, and what the mistake is.
    """

    found: dict[str, Connection]
    mistakes: dict[str, str]


def connections_file(folders: Folders, kind: str) -> Path:
    """Returns the file of a type's connections."""
    return folders.connections / f"{kind}.toml"


def read_connections(folders: Folders) -> Connections:
    """Reads every connection file, as it is now.

    A file with a mistake loses its own connections and no other file's. A name in two
    files is a mistake of both: nothing tells which of them is meant.
    """
    files_read: dict[str, dict[str, Connection]] = {}
    mistakes: dict[str, str] = {}
    try:
        paths = sorted(folders.connections.glob("*.toml"))
    except OSError as exc:
        return Connections({}, {folders.connections.name: f"it cannot be read: {exc}"})
    for path in paths:
        if path in folders.leftovers:
            continue
        try:
            files_read[path.name] = connections_in(read_toml(path), path.stem)
        except FileNotFoundError:
            continue
        except ConfigError as exc:
            mistakes[path.name] = str(exc)
    holders: dict[str, list[str]] = {}
    for file, inside in files_read.items():
        for name in inside:
            holders.setdefault(name.lower(), []).append(file)
    for name, where in holders.items():
        if len(where) > 1:
            said = f"{name} is in {' and in '.join(where)}: each name is one connection"
            mistakes |= dict.fromkeys(where, said)
    found = {
        name: connection
        for file, inside in files_read.items()
        if file not in mistakes
        for name, connection in inside.items()
    }
    return Connections(_with_environments(found), mistakes)


def _with_environments(found: dict[str, Connection]) -> dict[str, Connection]:
    """Gives one that works with another the environment of that one."""
    return {
        name: replace(connection, environment=used.environment)
        if (used := working_with(connection, found))
        else connection
        for name, connection in found.items()
    }


def working_with(
    connection: Connection, found: dict[str, Connection]
) -> Connection | None:
    """Returns the connection that another one names in its settings, if it is there."""
    for field in systems()[connection.type].fields:
        used = found.get(connection.settings[field.key]) if field.of else None
        if used and used.type == field.of:
            return used
    return None


def full_settings(
    connection: Connection, found: dict[str, Connection]
) -> dict[str, Any]:
    """Returns the settings to run with: for a connection's name, the settings of it."""
    used = working_with(connection, found)
    if used is None:
        return connection.settings
    [key] = (x.key for x in systems()[connection.type].fields if x.of)
    return connection.settings | {key: used.settings}


def connections_in(raw: dict[str, Any], kind: str) -> dict[str, Connection]:
    """Returns the connections of one file, by their name.

    Args:
        raw: what the file says.
        kind: the type of system its name gives.

    Raises:
        ConfigError: anything in it is not what it has to be.
    """
    system = systems().get(kind)
    if system is None:
        raise ConfigError("this version of Cela does not know this type of system")
    listed = raw.get("connection", [])
    if set(raw) - {"connection"} or not isinstance(listed, list):
        raise ConfigError("it has only [[connection]], once for each connection")
    found: dict[str, Connection] = {}
    for number, value in enumerate(listed, start=1):
        try:
            connection = _connection(value, system)
        except ValueError as exc:
            raise ConfigError(f"connection {number}: {exc}") from None
        if connection.name.lower() in {name.lower() for name in found}:
            raise ConfigError(f"{connection.name} is there twice")
        found[connection.name] = connection
    return found


def _connection(value: object, system: System) -> Connection:
    """Reads one connection strictly: a key it does not know is a mistake.

    Raises:
        ValueError: what is wrong with it.
    """
    if not isinstance(value, dict):
        raise ValueError("it is not a [[connection]]")
    # `purpose` is of a version of before: nothing reads it, and it is no mistake.
    known = {"name", "purpose", "about", "allow", "paused"}
    known |= {field.key for field in system.fields}
    known |= {"environment"} if system.environment else set()
    known |= {"approved"} if system.approves else set()
    if unknown := sorted(set(value) - known):
        raise ValueError(f"{unknown[0]} is not one of its keys")
    name, environment = value.get("name"), value.get("environment")
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise ValueError(
            "name is needed: up to 64 letters, digits, hyphens and underscores, with a"
            " letter first"
        )
    if environment is not None and environment not in ENVIRONMENTS:
        raise ValueError(f"environment is one of {', '.join(ENVIRONMENTS)}")
    if "about" in value and not _is_line(value["about"]):
        raise ValueError("about is one line of text")
    paused, allow = value.get("paused", False), value.get("allow", [])
    if not isinstance(paused, bool):
        raise ValueError("paused is true or false")
    if not isinstance(allow, list) or not all(x in system.exceptions for x in allow):
        raise ValueError("allow has an exception that this type does not offer")
    settings = {field.key: _setting(value, field) for field in system.fields}
    if system.approves:
        settings["approved"] = value.get("approved")
        if settings["approved"] is not None and not _is_line(settings["approved"]):
            raise ValueError("approved is what the page writes there, and nobody else")
    system.check().check_settings(settings)
    about = value.get("about")
    return Connection(
        name, system.id, environment, about, tuple(allow), paused, settings
    )


def _setting(value: dict[str, Any], field: Field) -> Any:
    given = value.get(field.key)
    if field.optional and given in (None, ""):
        return None
    texts = given if field.list else [given]
    if not isinstance(texts, list) or not texts or not all(map(_is_line, texts)):
        raise ValueError(f"{field.key} is needed: {field.label}")
    if field.choices and given not in field.choices:
        raise ValueError(f"{field.key} is one of {', '.join(field.choices)}")
    return given


def _is_line(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip()) and value.isprintable()
