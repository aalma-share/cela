"""In the place of mssql_python, where the tests run without it: it reaches nothing."""

from collections.abc import Iterator
from typing import Any


class Error(Exception):
    """As the driver's: with the code of ODBC and the number of the server."""

    def __init__(self, text: str, sqlstate: str = "", native_error: int = 0) -> None:
        super().__init__(text)
        self.ddbc_error = text
        self.sqlstate = sqlstate
        self.native_error = native_error


class Cursor:
    """Answers each statement with the tables that the test left for it."""

    def __init__(self, session: "Session") -> None:
        self.session, self.tables = session, []

    @property
    def description(self) -> list[tuple[Any, ...]] | None:
        if not self.tables:
            return None
        # A column is its name, or all that the driver says of it when it matters.
        blank = (str, None, None, None, None, True)
        return [
            (each, *blank) if isinstance(each, str) else each
            for each in self.tables[0][0]
        ]

    def execute(self, sql: str, use_prepare: bool = True) -> "Cursor":
        self.session.asked.append(sql)
        brings = self.session.brings.get(sql, [])
        if isinstance(brings, Error):
            raise brings
        self.tables = [(columns, iter(rows)) for columns, rows in brings]
        return self

    def __iter__(self) -> Iterator[Any]:
        return self.tables[0][1]

    def fetchone(self) -> Any:
        return next(self.tables[0][1], None)

    def close(self) -> None:
        self.session.ended.append("cursor")

    def nextset(self) -> bool:
        # As the real one, it reads first all that is left of this one.
        for _ in self.tables[0][1] if self.tables else ():
            pass
        del self.tables[:1]
        return bool(self.tables)


class Session:
    """What `connect` gives: it writes down what it was asked, and how it ended."""

    def __init__(self) -> None:
        self.brings: dict[str, Any] = {}
        self.asked: list[str] = []
        self.ended: list[str] = []
        self.address, self.given = "", {}

    def cursor(self) -> Cursor:
        return Cursor(self)

    def rollback(self) -> None:
        self.ended.append("rollback")

    def close(self) -> None:
        self.ended.append("close")


session = Session()


def connect(address: str, **given: Any) -> Session:
    session.address, session.given = address, given
    if isinstance(refuses := session.brings.get("connect"), Error):
        raise refuses
    return session


def pooling(enabled: bool) -> None:
    assert not enabled
