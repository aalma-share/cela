"""In the place of pymongo and bson, where the tests run without them: no server."""

import uuid
from collections.abc import Iterator
from types import ModuleType, SimpleNamespace
from typing import Any


class PyMongoError(Exception):
    """What went wrong, as the driver says it."""


class ServerSelectionTimeoutError(PyMongoError):
    """No server answered."""


class OperationFailure(PyMongoError):  # noqa: N818 - the name that the driver gives it
    """What a server said no to."""

    def __init__(self, text: str, code: int) -> None:
        super().__init__(f"{text}, full error: {{}}")
        self.code, self.details = code, {"errmsg": text}


class BSONError(Exception):
    """What is not as MongoDB has it."""


class ObjectId:
    """An id."""

    def __init__(self, text: str) -> None:
        if len(text) != 24:
            raise BSONError(f"{text!r} is not a valid ObjectId")
        self.text = text


class Binary(bytes):
    """Bytes of a kind."""

    subtype: int

    def __new__(cls, data: bytes, subtype: int = 0) -> "Binary":
        self = super().__new__(cls, data)
        self.subtype = subtype
        return self

    def as_uuid(self) -> uuid.UUID:
        return uuid.UUID(bytes=bytes(self))


def object_hook(one: dict[str, Any], options: object) -> Any:
    """Returns what the driver makes of an object of JSON, of those used here."""
    if "$oid" in one:
        return ObjectId(one["$oid"])
    if "$regex" in one:
        raise AssertionError("the driver would lose what is beside it")
    return one


def default(value: object, options: object) -> Any:
    """Returns how the driver writes a value, of those used here."""
    if isinstance(value, ObjectId):
        return {"$oid": value.text}
    raise TypeError(value)


def encode(command: dict[str, Any]) -> bytes:
    """Looks at whether a command can be sent."""
    for value in command.values():
        if isinstance(value, int) and value >= 2**63:
            raise OverflowError("MongoDB can only handle up to 8-byte ints")
    return b""


class Cursor:
    """Documents that came, and whether it was closed."""

    def __init__(self, documents: Any, ended: list[str]) -> None:
        self.documents, self.ended = documents, ended

    def __enter__(self) -> Iterator[dict[str, Any]]:
        return iter(self.documents)

    def __exit__(self, *_: object) -> None:
        self.ended.append("cursor")


class Database:
    """One database of the client."""

    def __class_getitem__(cls, of: object) -> type["Database"]:
        return cls

    def __init__(self, client: "MongoClient", name: str) -> None:
        self.client, self.name = client, name

    def _brought(self, command: Any) -> Any:
        name = command if isinstance(command, str) else next(iter(command))
        if isinstance(command, dict):
            self.client.asked.append((self.name, command))
        brings = self.client.brings.get(name, {"ok": 1.0})
        if isinstance(brings, Exception):
            raise brings
        return brings

    def command(self, command: Any, **more: Any) -> Any:
        return self._brought(command)

    def cursor_command(self, command: Any, **more: Any) -> Cursor:
        return Cursor(self._brought(command), self.client.ended)


class MongoClient:
    """What reaches the servers: it writes down what it was given and asked.

    Attributes:
        brings: for each command, what it brings, or what goes wrong.
    """

    brings: dict[str, Any] = {}
    asked: list[tuple[str, dict[str, Any]]] = []
    ended: list[str] = []
    given: dict[str, Any] = {}

    def __class_getitem__(cls, of: object) -> type["MongoClient"]:
        return cls

    def __init__(self, servers: list[str], **given: Any) -> None:
        type(self).given = {"servers": servers} | given
        if isinstance(refuses := self.brings.get("connect"), Exception):
            raise refuses
        self.admin = self["admin"]

    def __enter__(self) -> "MongoClient":
        return self

    def __exit__(self, *_: object) -> None:
        self.ended.append("client")

    def __getitem__(self, name: str) -> Database:
        return Database(self, name)

    def get_database(self, name: str, *_: object) -> Database:
        return Database(self, name)


def _module(name: str, **has: Any) -> ModuleType:
    module = ModuleType(name)
    vars(module).update(has)
    return module


_json_util = _module(
    "bson.json_util",
    RELAXED_JSON_OPTIONS=SimpleNamespace(with_options=lambda **_: None),
    object_hook=object_hook,
    default=default,
)
_errors = _module(
    "pymongo.errors",
    PyMongoError=PyMongoError,
    OperationFailure=OperationFailure,
    ServerSelectionTimeoutError=ServerSelectionTimeoutError,
)
# What sys.modules has instead of them.
MODULES = {
    "bson": _module("bson", json_util=_json_util, encode=encode),
    "bson.json_util": _json_util,
    "bson.binary": _module("bson.binary", Binary=Binary, UUID_SUBTYPE=4),
    "bson.codec_options": _module(
        "bson.codec_options",
        CodecOptions=dict,
        DatetimeConversion=SimpleNamespace(DATETIME_AUTO="auto"),
    ),
    "bson.errors": _module("bson.errors", BSONError=BSONError),
    "pymongo": _module("pymongo", MongoClient=MongoClient),
    "pymongo.database": _module("pymongo.database", Database=Database),
    "pymongo.errors": _errors,
    "pymongo.read_preferences": _module(
        "pymongo.read_preferences",
        ReadPreference=SimpleNamespace(PRIMARY_PREFERRED="primaryPreferred"),
    ),
}
