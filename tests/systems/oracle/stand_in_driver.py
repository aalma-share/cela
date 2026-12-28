"""In the place of oracledb, where the tests run without it: it reaches nothing."""

from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

DB_TYPES = (
    *("BFILE", "BINARY_FLOAT", "BLOB", "CLOB", "JSON", "NCLOB", "NUMBER", "OBJECT"),
    *("INTERVAL_DS", "INTERVAL_YM"),
    *("TIMESTAMP", "TIMESTAMP_LTZ", "TIMESTAMP_TZ", "VARCHAR", "VECTOR"),
)
for _name in DB_TYPES:
    globals()[f"DB_TYPE_{_name}"] = _name
defaults = SimpleNamespace(fetch_decimals=False, fetch_lobs=True)


class Error(Exception):
    """As the driver's: its text has the code, and where to read of it."""


class DbObject:
    """An object of the database, or a list of them."""

    def __init__(
        self, given: dict[str, tuple[str, Any]] | list[Any], of: str = "VARCHAR"
    ) -> None:
        self.aslist = lambda: given
        if isinstance(given, list):
            self.type = SimpleNamespace(iscollection=True, element_type=of)
            return
        parts = [SimpleNamespace(name=x, type=given[x][0], scale=6) for x in given]
        self.type = SimpleNamespace(iscollection=False, attributes=parts)
        self.__dict__.update({name: value for name, (_, value) in given.items()})


class LOB:
    """A long text, of which only a part is read."""

    def __init__(self, text: str) -> None:
        self.text = text

    def read(self, at: int, most: int) -> str:
        return self.text[at - 1 : at - 1 + most]

    def getfilename(self) -> tuple[str, str]:
        return "DIR", self.text


class Cursor:
    """Answers each statement with what the test left for it."""

    def __init__(self, session: "Session") -> None:
        self.session, self.arraysize, self.prefetchrows = session, 100, 2
        self.description, self.rows = [], iter(())

    def execute(self, sql: str) -> "Cursor":
        self.session.asked.append(sql)
        brings = self.session.brings.get(sql, ([], []))
        if isinstance(brings, Error):
            raise brings
        columns, rows = brings
        told = [(x, "VARCHAR", None) if isinstance(x, str) else x for x in columns]
        self.description = [
            SimpleNamespace(name=name, type_code=kind, scale=scale)
            for name, kind, scale in told
        ]
        self.rows = iter(rows)
        return self

    def __iter__(self) -> Iterator[Any]:
        return self.rows

    def fetchone(self) -> Any:
        return next(self.rows, None)


class Session:
    """What `connect` gives: it writes down what it was asked, and how it ended."""

    version = "19.22.0.0.0"

    def __init__(self) -> None:
        self.brings: dict[str, Any] = {}
        self.asked: list[str] = []
        self.ended: list[str] = []
        self.given: list[dict[str, Any]] = []
        self.autocommit, self.call_timeout = True, 0
        # What each name of the database refuses with, by how it is asked for.
        self.refuses: dict[str, Error] = {}

    def cursor(self) -> Cursor:
        return Cursor(self)

    def rollback(self) -> None:
        self.ended.append("rollback")

    def close(self) -> None:
        self.ended.append("close")


session = Session()


def connect(**given: Any) -> Session:
    session.given.append(given)
    for how, exc in session.refuses.items():
        if how in given:
            raise exc
    return session
