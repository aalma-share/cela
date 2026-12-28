"""Which commands a connection of MongoDB may run: only those that read.

MongoDB has no session that only reads, so the lists are the only barrier: the commands
with what each one takes, and the stages of an aggregate. What is in none is refused.
"""

import difflib
import json
import re
import tomllib
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from base.errors import RefusedError
from base.names import AGENTS
from systems.sql import guard
from systems.sql.connect import check_address, check_name

PORT = 27017
# Where a login is, when the owner does not say.
LOGINS = "admin"
# The name of a cluster of Atlas, whose servers are asked of the DNS.
BY_NAME = "mongodb+srv://"

_HERE = Path(__file__).parent
_STAGES = "The stages of an aggregate"
_OF_THE_SERVER = "The server, and what is running there"
# What a list has for a command that takes any name.
_ANY = "NAME*"
# What MongoDB has in the name of no database.
_NOT_IN_A_DATABASE = frozenset(' /\\."$\0')
# Where the hash of the passwords is, and the keys that the servers sign with. The log
# of what was written has the hash of a password that was changed.
_SECRET = re.compile(
    r"system\.(?:users|new_users|backup_users|keys)|(?:system\.)?external_validation_keys"
    r"|oplog\.(?:rs|\$main)"
)
# What names another collection inside a command.
_NAMES_ONE = ("from", "coll", "$unionWith")
# Where somebody writes what they want, and the log of the server keeps it.
_WRITTEN_BY_HAND = ("$comment", "$where", "$function", "$accumulator")
# With linearizable, or for a moment in time, the server writes down that it was asked.
_CONCERNS = ("local", "available", "majority", "snapshot")
# What an explain looks at, of what is on the list.
_EXPLAINED = ("find", "aggregate", "count", "distinct")
# What MongoDB takes, one inside another.
_DEEPEST = 100
_HOW = (
    """write it as {"find": "orders", "filter": {"status": "A"}}, with every name"""
    """ between double quotes, an id as {"$oid": "65a1..."} and a date as"""
    """ {"$date": "2026-01-31T00:00:00Z"}"""
)


def _read(file: str) -> dict[str, Any]:
    return tomllib.loads((_HERE / file).read_text(encoding="utf-8"))


_LISTS = _read("reads.toml")
STAGES = frozenset(_LISTS[_STAGES])
COMMANDS = {
    name: tuple(takes.split())
    for title, commands in _LISTS.items()
    for name, takes in commands.items()
    if title != _STAGES
}
OF_THE_SERVER = frozenset(_LISTS[_OF_THE_SERVER])
# The ones whose value is the name of a collection.
OF_A_COLLECTION = frozenset(_LISTS["What is in a collection"])
LEFT_OUT = {
    name: why for why, names in _read("left-out.toml").items() for name in names
}


@dataclass(frozen=True)
class Asked:
    """What a request asks of MongoDB, once it has passed.

    Attributes:
        name: the command, such as find.
        command: all of it, as the JSON said it.
        database: the one it names, or None for the one of the connection.
        rows: how many documents to bring.
    """

    name: str
    command: dict[str, Any]
    database: str | None
    rows: int


def check_settings(settings: dict[str, Any]) -> None:
    """Checks a connection's own settings, as its file has them.

    Raises:
        ValueError: what is wrong with them.
    """
    servers = settings["servers"]
    if any(one.startswith(BY_NAME) for one in servers) and len(servers) > 1:
        raise ValueError(f"servers has either one {BY_NAME} or the names of servers")
    for one in servers:
        if "@" in one or one.startswith("mongodb://"):
            raise ValueError(
                "servers is their names alone, such as db1.example.com:27017, and not"
                " the whole text to connect with, which has the password"
            )
        server, colon, port = one.removeprefix(BY_NAME).partition(":")
        if port and one.startswith(BY_NAME):
            raise ValueError(f"an address that begins with {BY_NAME} has no port")
        check_address({"server": server, "port": port or ("none" if colon else None)})
    for key in ("database", "user", "logins"):
        if settings[key]:
            check_name(key, settings[key])
    if not _is_database(settings["database"]):
        raise ValueError(
            "database is the name of one, which has no space, dot, bar, quote nor $"
        )


def _is_database(name: Any) -> bool:
    if not isinstance(name, str) or not name:
        return False
    # The logins that another system keeps are in the only one with a dollar.
    return name == "$external" or not _NOT_IN_A_DATABASE & {*name}


def address(server: str) -> tuple[str, int]:
    """Returns the name of a server of a connection, and its port."""
    name, _, port = server.partition(":")
    return name, int(port or PORT)


def login(settings: dict[str, Any]) -> tuple[str, str] | None:
    """Returns whose password it needs, and its user, or None when it needs none."""
    if not (user := settings["user"]):
        return None
    where = ",".join(settings["servers"])
    return f"mongodb/{where}/{settings['logins'] or LOGINS}/{user}", user


def check(request: dict[str, Any], settings: dict[str, Any]) -> str:
    """Returns the verdict on a request: this type only reads.

    Raises:
        RefusedError: it is not a read.
    """
    del settings
    read(request)
    return "read"


def read(request: dict[str, Any]) -> Asked:
    """Returns the command that a request asks for, once it passes.

    Raises:
        RefusedError: it does not.
    """
    asked = guard.asked(request)
    command = _json(asked.sql)
    for key, value in [*_each(command)]:
        _check_inside(key, value)
    database = None
    if "$db" in command and not _is_database(database := command.pop("$db")):
        raise RefusedError(
            '$db is the name of a database, as in "$db": "dw", which has no space, dot,'
            " bar, quote nor $"
        )
    name = next(iter(command), "")
    _check_command(name, command)
    return Asked(name, command, database, asked.rows)


def _json(text: str) -> dict[str, Any]:
    """Returns the command, with no name that is twice in it."""
    try:
        command = json.loads(
            text, object_pairs_hook=_no_repeats, parse_constant=_no_constant
        )
    except (ValueError, RecursionError) as exc:
        why = str(exc) if isinstance(exc, ValueError) else "it has too much inside"
        raise RefusedError(f"it is not a command in JSON ({why}): {_HOW}") from None
    if not isinstance(command, dict):
        raise RefusedError(f"a command is one object of JSON: {_HOW}")
    return command


def _no_repeats(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    found = {}
    for name, value in pairs:
        if name in found:
            raise ValueError(f"{name} is twice in the same object")
        found[name] = value
    return found


def _no_constant(name: str) -> None:
    raise ValueError(f'{name} goes as {{"$numberDouble": "{name}"}}')


def _each(command: dict[str, Any]) -> Iterator[tuple[str, Any]]:
    """Gives every name that a command has at any depth, with its value."""
    left: list[tuple[Any, int]] = [(command, 1)]
    while left:
        one, depth = left.pop()
        if depth > _DEEPEST:
            raise RefusedError(f"MongoDB takes no more than {_DEEPEST} levels")
        if isinstance(one, dict):
            yield from one.items()
        inside = one.values() if isinstance(one, dict) else one
        left += [(x, depth + 1) for x in inside if isinstance(x, dict | list)]


def _check_inside(key: str, value: Any) -> None:
    """Refuses what no command may have, wherever it is."""
    if key in _NAMES_ONE and isinstance(value, str):
        _check_collection(value)
    if key in _WRITTEN_BY_HAND:
        _check_names_no_agent(key, value)


def _check_names_no_agent(key: str, value: Any) -> None:
    for text in _texts(value):
        if found := AGENTS.search(text):
            raise RefusedError(
                f"{key} says {found.group()}, and what runs there names no agent: take"
                " it out"
            )


def _texts(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict | list):
        yield from (text for one in value for text in _texts(one))
        if isinstance(value, dict):
            yield from (text for one in value.values() for text in _texts(one))


def _check_collection(name: str) -> None:
    if _SECRET.fullmatch(name):
        raise RefusedError(
            f"{name} has the hash of the passwords or the keys of the server:"
            ' {"usersInfo": 1, "$db": "admin"} says who there is'
        )


def _check_command(name: str, command: dict[str, Any]) -> None:
    """Refuses a command that is not on the list, or that has more than its own."""
    if name not in COMMANDS:
        raise _refused(name, COMMANDS, "command")
    value, takes = command[name], COMMANDS[name]
    for field in command:
        if field in (name, *takes) or (_ANY in takes and field not in LEFT_OUT):
            continue
        raise _refused_field(name, field)
    _check_names_no_agent("comment", command.get("comment"))
    concern = command.get("readConcern", {"level": "local"})
    if concern not in [{"level": level} for level in _CONCERNS]:
        raise RefusedError(
            'readConcern is {"level": one of'
            f" {', '.join(_CONCERNS)}}}: with any other the server writes in its log"
        )
    # An aggregate of a whole database, such as what runs now, has a 1 there.
    if name in OF_A_COLLECTION and not (name == "aggregate" and type(value) is int):
        if not isinstance(value, str):
            raise RefusedError(f"{name} takes the name of a collection, as a text")
        _check_collection(value)
    if name == "aggregate":
        _check_pipeline(command.get("pipeline"))
    if name == "profile" and (value != -1):
        raise RefusedError(
            "profile changes what the server writes down. With -1 it says what it does"
        )
    if name == "explain":
        _check_explained(value)


def _check_explained(inner: Any) -> None:
    name = next(iter(inner), "") if isinstance(inner, dict) else ""
    if name not in _EXPLAINED:
        raise RefusedError(
            "explain takes a find, an aggregate, a count or a distinct, as in"
            ' {"explain": {"find": "orders"}, "verbosity": "executionStats"}'
        )
    _check_command(name, inner)


def _check_pipeline(pipeline: Any) -> None:
    """Refuses a pipeline with a stage that is not on the list, however deep."""
    for name, _ in stages(pipeline):
        if name not in STAGES:
            raise _refused(name, STAGES, "stage")


def stages(pipeline: Any) -> Iterator[tuple[str, Any]]:
    """Gives every stage of a pipeline, with those of the ones that it has inside.

    Raises:
        RefusedError: it is not a list of stages.
    """
    if not isinstance(pipeline, list):
        raise RefusedError('a pipeline is a list, as in [{"$match": {"status": "A"}}]')
    for stage in pipeline:
        if not isinstance(stage, dict) or len(stage) != 1:
            raise RefusedError(
                "each stage of a pipeline is an object with one name, as in"
                ' {"$match": {"status": "A"}}'
            )
        ((name, of),) = stage.items()
        yield name, of
        for inner in _inside(name, of):
            yield from stages(inner)


def collections(command: dict[str, Any], database: str) -> list[tuple[str, str]]:
    """Returns what a command which passed reads: each database with its collection."""
    name = next(iter(command))
    of = command[name]
    if name == "explain":
        return collections(of, database)
    found = [(database, of)] if name in OF_A_COLLECTION else []
    if name == "dataSize":
        # It is the only one that says the database too.
        found = [tuple(of.split(".", 1))] if "." in of else []
    for stage, has in stages(command["pipeline"]) if name == "aggregate" else ():
        if stage in ("$lookup", "$graphLookup"):
            has = has.get("from")
        if stage in ("$lookup", "$graphLookup", "$unionWith"):
            one = has if isinstance(has, dict) else {"coll": has}
            found.append((one.get("db", database), one.get("coll")))
    # An aggregate of a whole database, or of documents it has written, names none.
    return list(dict.fromkeys(pair for pair in found if isinstance(pair[1], str)))


def _inside(name: str, of: Any) -> list[Any]:
    """Returns the pipelines that a stage has inside."""
    if not isinstance(of, dict):
        return []
    if name == "$facet":
        return list(of.values())
    if name in ("$rankFusion", "$scoreFusion"):
        given = of.get("input")
        of = given.get("pipelines") if isinstance(given, dict) else None
        return list(of.values()) if isinstance(of, dict) else []
    has_one = name in ("$lookup", "$unionWith") and "pipeline" in of
    return [of["pipeline"]] if has_one else []


def those_like(name: str, known: Iterable[str]) -> str:
    """Returns what to add to why a name is not there: the ones that look like it."""
    names = sorted(known)
    like = [x for x in names if x.lower() == name.lower()]
    if not like:
        lower = [x.lower() for x in names]
        close = difflib.get_close_matches(name.lower(), lower, n=5)
        like = [x for x in names if x.lower() in close]
    return f". These look like it: {', '.join(like)}" if like else ""


def _refused(name: str, known: Iterable[str], what: str) -> RefusedError:
    """Returns why a command or a stage does not run, and which one could."""
    if why := LEFT_OUT.get(name):
        return RefusedError(f"{name} is not one that runs here: {why}")
    if name.startswith("$") and what == "command":
        return RefusedError(f"a command begins with its name: {_HOW}")
    said = f"{name!r} is not a {what} on the list of those that only read"
    return RefusedError(said + those_like(name, known))


def _refused_field(name: str, field: str) -> RefusedError:
    """Returns why a command does not take a field."""
    if why := LEFT_OUT.get(f"{name} {field}") or LEFT_OUT.get(field):
        return RefusedError(f"{name} does not take {field} here: {why}")
    takes = ", ".join(COMMANDS[name]) or "nothing else"
    return RefusedError(f"{name} does not take {field} here. It takes {takes}")
