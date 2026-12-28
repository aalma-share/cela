"""In the place of psycopg, where the tests run without it: it reaches nothing."""

from collections.abc import Iterator
from types import ModuleType, SimpleNamespace
from typing import Any

# No columns and no rows.
NOTHING: Any = ([], [])


class Error(Exception):
    """What went wrong, as psycopg says it."""

    def __init__(
        self, text: str, sqlstate: str | None = None, hint: str | None = None
    ) -> None:
        super().__init__(text)
        self.sqlstate = sqlstate
        # Only what the server says has its parts.
        primary = text if sqlstate else None
        self.diag = SimpleNamespace(message_primary=primary, message_hint=hint)


class Loader:
    """How a value that came is read."""


class AdaptersMap:
    """Which loader reads each type."""

    def __init__(self, types: object) -> None:
        self.loaders: dict[int, type[Loader]] = {}

    def register_loader(self, oid: int, loader: type[Loader]) -> None:
        self.loaders[oid] = loader


class Cursor:
    """What a statement brought.

    Attributes:
        description: none until a row comes.
    """

    def __init__(self, session: "Session") -> None:
        self.session = session
        self.description: list[Any] | None = None
        self.rows: Any = iter(())

    def execute(self, sql: str) -> "Cursor":
        self.rows = iter(self._brought(sql)[1])
        return self

    def _brought(self, sql: str) -> Any:
        self.session.asked.append(sql)
        brings = self.session.brings.get(sql, NOTHING)
        if isinstance(brings, Exception):
            raise brings
        return brings

    def stream(self, sql: str) -> Iterator[Any]:
        columns, rows = self._brought(sql)
        try:
            for row in rows:
                self.description = [SimpleNamespace(name=column) for column in columns]
                yield row
        finally:
            self.session.ended.append("read")

    def fetchone(self) -> Any:
        return next(self.rows, None)

    def fetchall(self) -> list[Any]:
        return list(self.rows)


class Protocol:
    """What a session gives to ask for the columns alone."""

    def __init__(self, session: "Session") -> None:
        self.session, self.prepared = session, ""

    def prepare(self, name: bytes, sql: bytes) -> None:
        self.prepared = sql.decode()

    def describe_prepared(self, name: bytes) -> Any:
        columns, _ = self.session.brings.get(self.prepared, NOTHING)
        return SimpleNamespace(
            nfields=len(columns), fname=lambda at: columns[at].encode()
        )


class Session:
    """What `connect` gives: it writes down what it was asked, and how it ended.

    Attributes:
        brings: for each statement, its columns and its rows, or what goes wrong.
    """

    def __init__(self) -> None:
        self.brings: dict[str, Any] = {}
        self.asked: list[str] = []
        self.ended: list[str] = []
        self.given: dict[str, Any] = {}
        self.read_only: bool | None = None
        self.pgconn = Protocol(self)

    def cursor(self) -> Cursor:
        return Cursor(self)

    def execute(self, sql: str) -> Cursor:
        assert self.read_only, "a transaction that could write had begun"
        return self.cursor().execute(sql)

    def rollback(self) -> None:
        self.ended.append("rollback")

    def close(self) -> None:
        self.ended.append("close")


session = Session()


def connect(**given: Any) -> Session:
    session.given = given
    if isinstance(refuses := session.brings.get("connect"), Exception):
        raise refuses
    return session


def conninfo_to_dict(said: str) -> dict[str, str]:
    """Returns what a text to connect with says, each word with no space around it."""
    if said.count("=") != len(said.split()):
        raise Error('missing "=" after it')
    return dict(pair.split("=") for pair in said.split())


adapters = SimpleNamespace(types=None)
adapt = ModuleType("psycopg.adapt")
adapt.AdaptersMap, adapt.Loader = AdaptersMap, Loader  # type: ignore[attr-defined]
conninfo = ModuleType("psycopg.conninfo")
conninfo.conninfo_to_dict = conninfo_to_dict  # type: ignore[attr-defined]
