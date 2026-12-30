"""Runs one command of MongoDB that only reads, and writes down what it answers."""

import contextlib
import json
import re
from collections.abc import Iterable, Iterator
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import bson
from bson import json_util
from bson.binary import UUID_SUBTYPE, Binary
from bson.codec_options import CodecOptions, DatetimeConversion
from bson.errors import BSONError
from pymongo import MongoClient
from pymongo.database import Database
from pymongo.errors import OperationFailure, PyMongoError, ServerSelectionTimeoutError
from pymongo.read_preferences import ReadPreference

from base import limit
from base.ran import call, noted
from base.systems import Outcome
from base.trust import authorities
from systems.mongodb.check import (
    BY_NAME,
    LOGINS,
    OF_THE_SERVER,
    Asked,
    address,
    collections,
    login,
    read,
    those_like,
)
from systems.sql import answer
from systems.sql.answer import NotReachedError
from systems.sql.connect import check_encrypts, encrypts, password

_ANSWERS_MILLISECONDS = 20_000
# The authorities that Windows trusts. The driver asks Windows, but not when a variable
# left for another program names a file of them.
_TRUSTED = Path("trusted.pem")
_ENCRYPTION: dict[str, dict[str, Any]] = {
    "checked": {"tls": True, "tlsCAFile": str(_TRUSTED)},
    "unchecked": {"tls": True, "tlsAllowInvalidCertificates": True},
    "none": {"tls": False},
}
# What the programs of the owner's see, and still something when there is no primary.
_FROM = ReadPreference.PRIMARY_PREFERRED
# One date that Python does not have, or one text that is not UTF-8, would have the
# driver bring none of the rest.
_AS_THEY_ARE: CodecOptions[dict[str, Any]] = CodecOptions(
    unicode_decode_error_handler="replace",
    datetime_conversion=DatetimeConversion.DATETIME_AUTO,
)
_JSON = json_util.RELAXED_JSON_OPTIONS.with_options(
    datetime_conversion=DatetimeConversion.DATETIME_AUTO
)
# The driver would send something else, with no word of it.
_OLD = ("$undefined", "$dbPointer")
_OF_A_PATTERN = frozenset("ilmsux")
# What the driver says of a value that is not what its name says.
_NOT_RIGHT = (
    *(BSONError, TypeError, ValueError, KeyError),
    *(AttributeError, ArithmeticError),
)
# These answer with documents, one after another.
_OF_DOCUMENTS = ("find", "aggregate", "listCollections", "listIndexes")
# What every answer has for the drivers.
_FOR_THE_DRIVER = ("ok", "operationTime", "lastCommittedOpTime")
# MongoDB says the same of a database that is empty and of one that does not exist.
_SEES_NONE = "this login sees no collection in it. Its name goes with its capitals"
_WRITES = {"insert", "update", "remove"}
_STOPPED, _NOT_LET_IN, _NOT_ALLOWED = 50, 18, 13
# The server says the command with what the driver put in it, and the driver ends with
# what it knows of every server.
_OF_THE_DRIVER = re.compile(
    r", (?:maxTimeMS: \d+|lsid: \{ id: UUID\([^)]*\) \}|\$clusterTime: \{ .*? \} \}"
    r'|\$db: "[^"]*"|\$readPreference: \{ mode: "\w+" \})'
    r"| \(configured timeouts.*|, Timeout: .*"
)
_TOO_OLD = re.compile(r"reports wire version (\d+),")
# What the driver calls by a number, which nobody else does.
_VERSIONS = {"8": "4.2", "7": "4.0", "6": "3.6", "5": "3.4", "4": "3.2", "3": "3.0"}


def run(request: dict[str, Any], settings: dict[str, Any], verdict: object) -> Outcome:
    """Runs the command that a request asks for. It only reads, whatever the verdict."""
    del verdict
    asked = read(request)
    try:
        command = _with_types(asked.command)
    except _NOT_RIGHT as exc:
        return Outcome("refused", f"a value is not as MongoDB has it: {exc}")
    try:
        with connected(settings) as client:
            return ask(client, asked, command, settings["database"])
    except NotReachedError as exc:
        return Outcome("failed", str(exc))


def test(settings: dict[str, Any]) -> Outcome:
    """Says who it signs in as, where, and whether that login could also write."""
    try:
        with connected(settings) as client:
            said = who(client, settings["database"])
    except NotReachedError as exc:
        return Outcome("failed", str(exc))
    return Outcome("done", text="\n".join(said))


@contextlib.contextmanager
def connected(settings: dict[str, Any]) -> Iterator[MongoClient[dict[str, Any]]]:
    """Gives a client of a connection's login, which the servers have let in.

    Raises:
        NotReachedError: they have not, with the reason.
    """
    servers, encryption = settings["servers"], settings["encryption"] or "checked"
    by_name = servers[0].startswith(BY_NAME)
    given = _ENCRYPTION[encryption]
    if encryption == "checked":
        _TRUSTED.write_text(authorities(), encoding="ascii")
    if whose := login(settings):
        of, user = whose
        # The driver proves that it has the password, and does not send it.
        given = given | {
            "username": user,
            "password": password(of),
            "authSource": settings["logins"] or LOGINS,
        }
    given = {
        # One alone is that one: the names that it has for the rest of its set may
        # say nothing to this machine.
        "directConnection": len(servers) == 1 and not by_name,
        "serverSelectionTimeoutMS": _ANSWERS_MILLISECONDS,
        "connectTimeoutMS": _ANSWERS_MILLISECONDS,
    } | given
    try:
        with noted(call("MongoClient", servers, secret=("password",), **given)):
            client = MongoClient(servers, **given)
    except PyMongoError as exc:
        raise NotReachedError(said(exc)) from None
    with client:
        try:
            _of_the_server(client, "ping")
        except ServerSelectionTimeoutError as exc:
            if not by_name:
                _check_encryption(servers, encryption)
            raise NotReachedError(_not_proven(said(exc))) from None
        except PyMongoError as exc:
            raise NotReachedError(said(exc)) from None
        yield client


def _check_encryption(servers: list[str], encryption: str) -> None:
    """Looks at whether a server has encryption and was asked without it.

    Or the other way round. Both end in a lost connection, and the driver says no more.

    Raises:
        NotReachedError: that is what it was.
    """
    for server, port in map(address, servers):
        with contextlib.suppress(OSError):
            if encryption != "none":
                check_encrypts(server, port)
            elif encrypts(server, port):
                raise NotReachedError(
                    f"{server} only answers with encryption: the owner chooses another"
                    " Encryption in the connection"
                )


def ask(
    client: MongoClient[dict[str, Any]], asked: Asked, command: dict[str, Any], own: str
) -> Outcome:
    """Runs one command that has passed.

    Args:
        client: what reaches the servers.
        asked: what the request said.
        command: its command, with the types of MongoDB.
        own: the database of the connection.
    """
    name = asked.name
    where = asked.database or ("admin" if name in OF_THE_SERVER else own)
    database = client.get_database(where, _AS_THEY_ARE, _FROM)
    command["maxTimeMS"] = limit.left() * 1000
    if name == "find":
        # So that the server looks for no more than what is brought.
        command["limit"] = command.get("limit") or asked.rows + 1
    for one in (command, command[name]):
        if isinstance(one, dict) and "pipeline" in one:
            # It answers with no aggregate that does not have it.
            one.setdefault("cursor", {})
    try:
        more = {"read_preference": _FROM, "codec_options": _AS_THEY_ARE}
        if name in _OF_DOCUMENTS:
            with (
                noted(call(f"client[{where!r}].cursor_command", command, **more)),
                database.cursor_command(command, **more) as found,
            ):
                outcome = _documents(found, asked.rows)
        else:
            with noted(call(f"client[{where!r}].command", command, **more)):
                reply = database.command(command, **more)
            outcome = _one(reply)
        # What a find brought says by itself that there is such a collection.
        sure = name == "find" and outcome.rows
        missing = [] if sure else _not_there(client, collections(asked.command, where))
        if _has_none(name, outcome) and not _collections(client[where]):
            missing = [f"{where}: {_SEES_NONE}"]
        return _with_notes(outcome, missing)
    except (PyMongoError, BSONError) as exc:
        return Outcome("failed", said(exc))


def _has_none(name: str, outcome: Outcome) -> bool:
    """Says whether an answer about a whole database has no collection in it."""
    if name == "dbStats":
        # On a sharded cluster, each of its servers says how many it has.
        return not re.search(r'"collections": [1-9]', outcome.text or "")
    return name == "listCollections" and not outcome.rows


def _with_notes(outcome: Outcome, missing: list[str]) -> Outcome:
    """Returns an answer with all that has to be known to read it well."""
    whys = [*filter(None, [outcome.why, *missing])]
    if not outcome.text and not whys:
        whys.append("it brought nothing")
    if "\ufffd" in (outcome.text or ""):
        whys.append(
            "a \ufffd may be in the place of bytes that are no text, and then a filter"
            " with it does not find them"
        )
    whys[1:] = [f"{why[0].upper()}{why[1:]}" for why in whys[1:]]
    return replace(outcome, why=". ".join(whys) or None)


def _documents(found: Iterable[dict[str, Any]], most: int) -> Outcome:
    """Returns the answer with the documents there are, each on a line of its own."""
    lines: list[str] = []
    left, why = answer.MAX_BYTES, None
    for document in found:
        if len(lines) == most:
            why = answer.only_first(most, "documents")
            break
        line = _written(document)
        left -= answer.size(line)
        if left < 0:
            why = (
                f"only the first {len(lines)} documents, since no more fit in an"
                " answer: ask for fewer of their fields, or for a part of them"
            )
            if not lines:
                why = (
                    "only the beginning of the first document, since the rest of it"
                    " does not fit in an answer: ask for fewer of its fields"
                )
                lines.append(answer.beginning(line, left + answer.size(line)))
            break
        lines.append(line)
    return Outcome("done", why, "\n".join(lines) or None, rows=len(lines))


def _one(reply: dict[str, Any]) -> Outcome:
    """Returns the answer of a command that says one thing, with no documents."""
    if isinstance(log := reply.get("log"), list):
        return _log(log, reply.get("totalLinesWritten", 0))
    kept = {
        key: value
        for key, value in reply.items()
        if key not in _FOR_THE_DRIVER and not key.startswith("$")
    }
    text = _written(kept, indent=1)
    return answer.joined(text.splitlines(keepends=True))


def _log(lines: list[str], written: int) -> Outcome:
    """Returns the answer with the end of a log, which is all that a server gives."""
    kept, left = [], answer.MAX_BYTES
    for line in reversed(lines):
        left -= answer.size(line) + 1
        if left < 0:
            break
        kept.append(f"{line.rstrip()}\n")
    why = None
    if (there := max(written, len(lines))) > len(kept):
        why = f"only the last {len(kept)} lines of {there}: the rest cannot be had here"
    return Outcome("done", why, "".join(reversed(kept)))


def _written(document: dict[str, Any], **how: Any) -> str:
    """Returns a document in the JSON of MongoDB, which a command takes back."""
    return json.dumps(_plain(document), ensure_ascii=False, **how)


def _plain(value: Any) -> Any:
    if isinstance(value, dict):
        return {name: _plain(inside) for name, inside in value.items()}
    if isinstance(value, list):
        return [_plain(inside) for inside in value]
    if isinstance(value, datetime):
        # The driver writes those before 1970 as a number, and they are read worse.
        return {"$date": f"{value.isoformat(timespec='milliseconds')}Z"}
    if isinstance(value, Binary) and (value.subtype, len(value)) == (UUID_SUBTYPE, 16):
        return {"$uuid": str(value.as_uuid())}
    try:
        return json_util.default(value, _JSON)
    except TypeError:
        return value


def _with_types(command: dict[str, Any]) -> dict[str, Any]:
    """Returns a command with each date, id and number as MongoDB keeps them.

    Raises:
        Exception: one of _NOT_RIGHT, when one is not what its name says.
    """
    made = json.loads(json.dumps(command), object_hook=_value)
    # What cannot be sent is known here, and not once it is being answered.
    bson.encode(made)
    return made


def _value(one: dict[str, Any]) -> Any:
    """Returns what an object of JSON is for MongoDB."""
    if "$regex" in one or "$symbol" in one or "$ref" in one:
        # The first is an operator too, and the driver would lose what is beside it. Of
        # the second it would make a text, which the check saw as something else, and of
        # the third it would change the order.
        return one
    if old := [name for name in _OLD if name in one]:
        raise ValueError(f"{old[0]} is no longer used, and would go as another value")
    pattern = one.get("$regularExpression")
    if isinstance(pattern, dict) and {*pattern["options"]} - _OF_A_PATTERN:
        raise ValueError("the options of a pattern are some of i, l, m, s, u and x")
    if isinstance(date := one.get("$date"), str) and len(one) == 1:
        moment = datetime.fromisoformat(date)
        return moment if moment.tzinfo else moment.replace(tzinfo=UTC)
    return json_util.object_hook(one, _JSON)


def _not_there(
    client: MongoClient[dict[str, Any]], read: list[tuple[str, str]]
) -> list[str]:
    """Returns what to say of the collections that a command reads and do not exist.

    MongoDB says the same of one that is empty and of one that does not exist.
    """
    missing = []
    # The database of the servers' own has collections that are in no list.
    for of in dict.fromkeys(database for database, _ in read if database != "config"):
        with contextlib.suppress(PyMongoError):
            there = _collections(client[of])
            missing += [
                _missing(name, of, there)
                for database, name in read
                if database == of and name not in there
            ]
    return missing


def _missing(name: str, database: str, there: list[str]) -> str:
    if name.startswith("system."):
        # Some logins read one of these that their list does not have.
        return f"this login does not see {name} in {database}: it may not be there"
    return (
        f"there is no {name} in {database} that this login sees. The names of"
        f" databases and collections go with their capitals{those_like(name, there)}"
    )


def _collections(database: Database[dict[str, Any]]) -> list[str]:
    """Returns the names of the collections of a database that the login may see."""
    command = {"listCollections": 1, "nameOnly": True, "authorizedCollections": True}
    more = {"read_preference": _FROM}
    with (
        noted(call(f"client[{database.name!r}].cursor_command", command, **more)),
        database.cursor_command(command, **more) as found,
    ):
        return [collection["name"] for collection in found]


def _of_the_server(
    client: MongoClient[dict[str, Any]], name: str, **more: Any
) -> dict[str, Any]:
    """Returns the answer to a command that is of the server and of no database."""
    given = {"read_preference": _FROM} | more
    with noted(call("client['admin'].command", name, **given)):
        return client.admin.command(name, **given)


def who(client: MongoClient[dict[str, Any]], own: str) -> list[str]:
    """Returns the lines that say who signed in, where, and what it may do.

    Raises:
        NotReachedError: the server did not say.
    """
    try:
        version = _of_the_server(client, "buildInfo")["version"]
        hello = _of_the_server(client, "hello")
        status = _of_the_server(client, "connectionStatus", showPrivileges=True)
        let_in = status["authInfo"]
        there = _collections(client[own])
    except PyMongoError as exc:
        raise NotReachedError(said(exc)) from None
    users = [
        f"{user['user']}, of {user['db']}" for user in let_in["authenticatedUsers"]
    ]
    lines = [f"Signed in as {users[0]}" if users else "With no login"]
    lines.append(f"MongoDB {version}")
    if "setName" in hello:
        lines[-1] += f", replica set {hello['setName']}"
    elif hello.get("msg") == "isdbgrid":
        lines[-1] += ", sharded"
    lines.append(f"Database {own}")
    if not there:
        lines[-1] += f": {_SEES_NONE}"
    may = [
        privilege
        for privilege in let_in["authenticatedUserPrivileges"]
        if _WRITES & set(privilege["actions"])
    ]
    if may or not users:
        lines.append(
            "This login could also change data there. Cela does not let it, and a login"
            " that only reads would not either"
            if users
            else "Whoever reaches this server could also change its data. Cela does not"
            " let the agent do it"
        )
    return lines


def said(exc: Exception) -> str:
    """Returns why a server did not answer, in its own words where it has some."""
    code = exc.code if isinstance(exc, OperationFailure) else None
    if code == _STOPPED:
        return (
            "the server stopped it: it took too long. Ask for less, or for a part of it"
        )
    if code == _NOT_LET_IN:
        return (
            "the server did not let it in: the login, its password or its"
            " authentication database is not right. The names go with their capitals"
        )
    details = getattr(exc, "details", None) or {}
    text = " ".join(str(details.get("errmsg") or exc).split())
    if old := _TOO_OLD.search(text):
        version = _VERSIONS.get(old[1], "older than 3.0")
        return f"it is a MongoDB {version}, and the driver reads 4.4 or later"
    if text.endswith("requires authentication"):
        return "it asks for a login: the owner writes it in the connection"
    text = _OF_THE_DRIVER.sub("", text) or "the driver did not say why"
    if code == _NOT_ALLOWED:
        text += (
            ". This login may not, or a name has other capitals: for MongoDB that is"
            " another database or another collection"
        )
    return text


def _not_proven(text: str) -> str:
    """Returns why it was not reached, with what may be done about a certificate."""
    if "CERTIFICATE_VERIFY_FAILED" not in text:
        return text
    return (
        f"the server did not prove who it is: {text}. Its certificate has to be of that"
        " name and trusted by this machine, or the owner may choose another Encryption"
    )
