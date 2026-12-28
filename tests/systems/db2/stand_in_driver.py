"""In the place of ibm_db, where the tests run without it: it reaches nothing."""

import sys
from types import SimpleNamespace
from typing import Any

SQL_ATTR_AUTOCOMMIT, SQL_AUTOCOMMIT_OFF, SQL_AUTOCOMMIT_ON = 102, 0, 1
SQL_ATTR_QUERY_TIMEOUT = 0
WINDOWS = "mbcs" if sys.platform == "win32" else "utf-8"


class Session:
    """What `connect` gives: it writes down what it was asked, and how it ended.

    Attributes:
        brings: for each statement, its columns and its rows. A column is its name, or
            its name, its type and how many digits it has.
    """

    def __init__(self) -> None:
        self.brings: dict[str, Any] = {}
        self.asked: list[str] = []
        self.ended: list[str] = []
        self.address = ""
        self.saves = SQL_AUTOCOMMIT_OFF
        self.given: dict[int, int] = {}


session = Session()


def connect(address: str, user: str, password: str, given: dict[int, int]) -> Session:
    assert (user, password) == ("", "")
    session.address, session.given = address, given
    if isinstance(refuses := session.brings.get("connect"), Exception):
        raise refuses
    return session


def autocommit(of: Session) -> int:
    return of.saves


def prepare(of: Session, sql: str, given: dict[int, int]) -> Any:
    assert given[SQL_ATTR_QUERY_TIMEOUT] < 300
    return SimpleNamespace(of=of, sql=sql, columns=[], rows=iter(()))


def execute(ran: Any) -> bool:
    ran.of.asked.append(ran.sql)
    brings = ran.of.brings.get(ran.sql, ([], []))
    if isinstance(brings, Exception):
        raise brings
    columns, rows = brings
    ran.columns = [(x, "string", 0) if isinstance(x, str) else x for x in columns]
    ran.rows = iter(rows)
    return True


def num_fields(ran: Any) -> int:
    return len(ran.columns)


def field_name(ran: Any, at: int) -> str:
    # As the real one: it takes what is in UTF-8 for what Windows writes.
    return ran.columns[at][0].encode().decode(WINDOWS)


def field_type(ran: Any, at: int) -> str:
    return ran.columns[at][1]


def field_precision(ran: Any, at: int) -> int:
    return ran.columns[at][2]


def fetch_tuple(ran: Any) -> tuple[Any, ...] | bool:
    return next(ran.rows, False)


def server_info(of: Session) -> Any:
    return SimpleNamespace(DBMS_NAME="DB2/LINUXX8664", DBMS_VER="11.05.0900")


def rollback(of: Session) -> None:
    of.ended.append("rollback")


def close(of: Session) -> None:
    of.ended.append("close")
