"""Reads an Oracle, in a transaction that only reads."""

import contextlib
import json
import re
import socket
import ssl
from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

import oracledb

from base import limit
from base.ran import call, noted
from base.request import MAX_ANSWER_BYTES
from base.systems import Outcome
from base.trust import trusted
from systems.oracle.check import PORT, login, read
from systems.sql import answer
from systems.sql.answer import NotReachedError
from systems.sql.connect import check_encrypts, password

_SIGN_IN_SECONDS = 15
# What the database does not let anything change in, from the first statement.
_BEGINS = "SET TRANSACTION READ ONLY"
# How many rows come in each trip, at most.
_AT_ONCE = 1000
# More than fits in an answer, which says that it was cut: the rest is not brought.
_MOST_OF_A_VALUE = MAX_ANSWER_BYTES
_WHO = """
SELECT
    USER,
    SYS_CONTEXT('USERENV', 'DB_NAME'),
    SYS_CONTEXT('USERENV', 'SERVICE_NAME')
FROM DUAL
"""
_WRITES = """
SELECT
    (
        SELECT COUNT(*)
        FROM SESSION_PRIVS p
        WHERE p.PRIVILEGE IN (
            'INSERT ANY TABLE', 'UPDATE ANY TABLE', 'DELETE ANY TABLE',
            'DROP ANY TABLE', 'ALTER ANY TABLE'
        )
    )
    + (
        SELECT COUNT(*)
        FROM ALL_TAB_PRIVS_RECD r
        WHERE r.GRANTEE <> 'PUBLIC'
            AND r.PRIVILEGE IN ('INSERT', 'UPDATE', 'DELETE', 'ALTER')
    )
    + (SELECT COUNT(*) FROM USER_TABLES)
FROM DUAL
"""
# The listener does not know the name as a service: then it may be a SID.
_NO_SUCH_SERVICE = ("DPY-6001", "ORA-12514")
_TOO_LONG = ("DPY-4024", "ORA-01013")
_NOT_PROVEN = ("CERTIFICATE_VERIFY_FAILED", "DPY-6006")
# What the driver writes for its makers.
_MAKERS = re.compile(r"\s*(?:Help: https?://\S+|\(CONNECTION_ID=[^)]*\))")
# What a time of Python has of the digits of its seconds: Oracle's may have 9.
_SIXTH = 6
# One comes without its zone, and the other in the database's and not in the session's.
_WITH_ZONE = (oracledb.DB_TYPE_TIMESTAMP_TZ, oracledb.DB_TYPE_TIMESTAMP_LTZ)
_TIMES = (
    *_WITH_ZONE,
    oracledb.DB_TYPE_TIMESTAMP,
    oracledb.DB_TYPE_INTERVAL_DS,
)
# Whole, since the format of the session may have two digits of the year.
_WHOLE = "'YYYY-MM-DD HH24:MI:SS.FF9"
# What a value may have lost on its way, and how to ask for all of it.
_NOTES = {
    "digits": (
        "a time comes with six digits of its seconds, and may have more in {}:"
        f" TO_CHAR(the column, {_WHOLE}') brings them, or TO_CHAR(the column) if it is"
        " an interval"
    ),
    "zone": (
        "a time comes without its zone, or in the database's, in {}:"
        f" TO_CHAR(the column, {_WHOLE} TZR') brings it"
    ),
    "number": (
        "a number inside {} comes right up to its 15th digit, and may have more: SELECT"
        " COLUMN_VALUE FROM TABLE(the list), or the part of the object by its name,"
        " brings them"
    ),
    "json": (
        "a time inside {} comes with no zone, and with six digits of its seconds at"
        " most: JSON_SERIALIZE(the column) brings it as it is"
    ),
}


def run(request: dict[str, Any], settings: dict[str, Any], verdict: object) -> Outcome:
    """Runs the read that a request asks for. It only reads, whatever the verdict."""
    del verdict
    asked = read(request, settings)
    try:
        with connected(settings) as session:
            return ask(session, asked.sql, asked.rows)
    except NotReachedError as exc:
        return Outcome("failed", str(exc))


def test(settings: dict[str, Any]) -> Outcome:
    """Says who it signs in as, where, and whether that login could also write."""
    try:
        with connected(settings) as session:
            said = who(session)
    except NotReachedError as exc:
        return Outcome("failed", str(exc))
    return Outcome("done", text="\n".join(said))


@contextlib.contextmanager
def connected(settings: dict[str, Any]) -> Iterator[Any]:
    """Gives a session of a connection's login, in which nothing can be changed.

    Raises:
        NotReachedError: there is none, with the reason.
    """
    of, user = login(settings)
    encryption = settings["encryption"] or "checked"
    if encryption != "none":
        check_encrypts(settings["server"], int(settings["port"] or PORT))
    given = {
        "user": user,
        "password": password(of),
        "host": settings["server"],
        "port": int(settings["port"] or PORT),
        "tcp_connect_timeout": _SIGN_IN_SECONDS,
        "retry_count": 0,
    } | _encryption(encryption)
    # Every digit of a number, and a long text only as far as it is read.
    oracledb.defaults.fetch_decimals = True
    oracledb.defaults.fetch_lobs = True
    try:
        session = _signed_in(given, settings["database"])
        session.call_timeout = limit.left() * 1000
        session.autocommit = False
        with noted(_BEGINS):
            session.cursor().execute(_BEGINS)
    except oracledb.Error as exc:
        raise NotReachedError(said(exc)) from None
    except socket.gaierror:
        raise NotReachedError(
            f"nobody here knows a server called {settings['server']}: the owner looks"
            " at its name, and at whether this machine is on its network"
        ) from None
    try:
        yield session
    finally:
        # It may be lost already, and then the server takes back what was done.
        with contextlib.suppress(oracledb.Error):
            session.rollback()
            session.close()


def _encryption(choice: str) -> dict[str, Any]:
    if choice == "none":
        return {"protocol": "tcp"}
    trusts = trusted()
    if choice == "unchecked":
        trusts.check_hostname = False
        trusts.verify_mode = ssl.CERT_NONE
    return {
        "protocol": "tcps",
        "ssl_context": trusts,
        "ssl_server_dn_match": choice == "checked",
    }


def _signed_in(given: dict[str, Any], database: str) -> Any:
    try:
        return _connect(given | {"service_name": database})
    except oracledb.Error as exc:
        # It was the listener that refused, before any password was sent.
        if not any(code in str(exc) for code in _NO_SUCH_SERVICE):
            raise
        not_a_service = exc
    try:
        return _connect(given | {"sid": database})
    except oracledb.Error:
        raise not_a_service from None


def _connect(given: dict[str, Any]) -> Any:
    with noted(call("oracledb.connect", secret=("password",), **given)):
        return oracledb.connect(**given)


def ask(session: Any, sql: str, rows: int) -> Outcome:
    """Runs one read that has passed."""
    cut: dict[str, set[str]] = {what: set() for what in _NOTES}
    try:
        cursor = session.cursor()
        cursor.arraysize = min(rows + 1, _AT_ONCE)
        cursor.prefetchrows = cursor.arraysize + 1
        with noted(sql):
            cursor.execute(sql)
            columns = [column.name for column in cursor.description]
            outcome = answer.brought([(columns, _rows(cursor, cut))], rows)
    except oracledb.Error as exc:
        return Outcome("failed", said(exc))
    except (ValueError, OverflowError) as exc:
        why = (
            f"the driver cannot read a value ({exc}). If it is a date before the year"
            " 1, ask for it as TO_CHAR(the column, 'SYYYY-MM-DD HH24:MI:SS')"
        )
        return Outcome("failed", why)
    why = [outcome.why] if outcome.why else []
    for what, names in cut.items():
        if names:
            why.append(_NOTES[what].format(", ".join(sorted(names)[:5])))
    return replace(outcome, why=". Also, ".join(why) or None)


def _rows(cursor: Any, cut: dict[str, set[str]]) -> Iterator[list[Any]]:
    """Gives the rows as the server has them, where the driver alters a value."""
    columns = cursor.description
    for row in cursor:
        yield [
            _shown(value, column.name, (column.type_code, column.scale), cut)
            for column, value in zip(columns, row, strict=True)
        ]


def _shown(
    value: Any, name: str, kind: tuple[Any, int | None], cut: dict[str, set[str]]
) -> Any:
    """Returns a value as the database writes it, and leaves in `cut` what it lost.

    Args:
        value: the value, as the driver gives it.
        name: the column it is in, whole or as a part of an object.
        kind: its type there, and how many digits its seconds may have.
        cut: the columns that lost each thing.
    """
    if value is None:
        return None
    if isinstance(value, oracledb.Cursor):
        return "(a CURSOR: ask for its SELECT alone)"
    if isinstance(value, oracledb.DbObject):
        return _json(_parts(value, name, cut))
    of, scale = kind
    if of in _WITH_ZONE:
        cut["zone"].add(name)
    if of in _TIMES and (scale is None or scale > _SIXTH):
        cut["digits"].add(name)
    if of == oracledb.DB_TYPE_JSON and _has_a_time(value):
        cut["json"].add(name)
    if of == oracledb.DB_TYPE_NUMBER and isinstance(value, float):
        # Inside an object the driver gives no other, and it holds 15 digits for sure.
        cut["number"].add(name)
        return Decimal(repr(value))
    return _SHOWN[of](value) if of in _SHOWN else value


def _parts(value: Any, name: str, cut: dict[str, set[str]]) -> Any:
    """Returns an object of the database as a list, or as names with their value."""

    def part(each: Any, kind: tuple[Any, int | None]) -> Any:
        if isinstance(each, oracledb.DbObject):
            return _parts(each, name, cut)
        return _shown(each, name, kind, cut)

    if value.type.iscollection:
        of = value.type.element_type
        return [part(each, (of, None)) for each in value.aslist()]
    return {
        x.name: part(getattr(value, x.name), (x.type, x.scale))
        for x in value.type.attributes
    }


def _has_a_time(value: Any) -> bool:
    """Says whether a JSON has a time or an interval, which is not a text there."""
    if isinstance(value, (dict, list)):
        return any(map(_has_a_time, value.values() if type(value) is dict else value))
    return isinstance(value, (datetime, timedelta))


def _json(value: Any) -> str:
    """Returns a value as JSON, with every digit of its numbers."""
    if isinstance(value, dict):
        each = [
            f"{json.dumps(x, ensure_ascii=False)}: {_json(value[x])}" for x in value
        ]
        return f"{{{', '.join(each)}}}"
    if isinstance(value, list):
        return f"[{', '.join(map(_json, value))}]"
    if isinstance(value, Decimal):
        return answer.text(value)
    return json.dumps(
        _days(value) if isinstance(value, timedelta) else value,
        ensure_ascii=False,
        default=answer.text,
    )


def _months(value: Any) -> str:
    """Returns an INTERVAL YEAR TO MONTH as Oracle writes it."""
    sign = "-" if value.years < 0 or value.months < 0 else ""
    return f"{sign}{abs(value.years)}-{abs(value.months)}"


def _days(value: timedelta) -> str:
    """Returns an INTERVAL DAY TO SECOND as Oracle writes it."""
    sign, value = ("-", -value) if value < timedelta() else ("", value)
    minutes, seconds = divmod(value.seconds, 60)
    part = f".{value.microseconds:06}".rstrip("0.")
    clock = f"{minutes // 60:02}:{minutes % 60:02}:{seconds:02}{part}"
    return f"{sign}{value.days} {clock}"


def _file(value: Any) -> str:
    folder, name = value.getfilename()
    return f"(a file of the server: {folder}/{name})"


_SHOWN: dict[Any, Callable[[Any], Any]] = {
    oracledb.DB_TYPE_BINARY_FLOAT: answer.real,
    oracledb.DB_TYPE_BFILE: _file,
    oracledb.DB_TYPE_CLOB: lambda value: value.read(1, _MOST_OF_A_VALUE),
    oracledb.DB_TYPE_NCLOB: lambda value: value.read(1, _MOST_OF_A_VALUE),
    oracledb.DB_TYPE_BLOB: lambda value: value.read(1, _MOST_OF_A_VALUE),
    oracledb.DB_TYPE_INTERVAL_DS: _days,
    oracledb.DB_TYPE_INTERVAL_YM: _months,
    oracledb.DB_TYPE_JSON: _json,
    oracledb.DB_TYPE_VECTOR: lambda value: str(list(value)),
}


def who(session: Any) -> list[str]:
    """Returns the lines that say who signed in, where, and what it may do.

    Raises:
        NotReachedError: the server did not say.
    """
    try:
        with noted(_WHO):
            user, database, service = session.cursor().execute(_WHO).fetchone()
        lines = [
            f"Signed in as {user}",
            f"Oracle {session.version}",
            f"Database {database}, by its service {service}",
        ]
    except oracledb.Error as exc:
        raise NotReachedError(said(exc)) from None
    try:
        with noted(_WRITES):
            [writes] = session.cursor().execute(_WRITES).fetchone()
        if writes:
            lines.append(
                "This login could also change data there. Cela does not let it, and a"
                " login that only reads would not either"
            )
    except oracledb.Error:
        lines.append("The server did not say whether this login could also change data")
    return lines


def said(exc: Exception) -> str:
    """Returns why the server was not read, in its own words where it has some."""
    text = " ".join(_MAKERS.sub("", str(exc)).split())
    if any(code in text for code in _TOO_LONG):
        return "it took too long and was stopped: ask for less, or for a part of it"
    if any(code in text for code in _NOT_PROVEN):
        return (
            f"the server did not prove who it is: {text.rstrip('.')}. Its certificate"
            " has to be of that name and trusted by this machine. If the connection has"
            " an Encryption, the owner may choose another"
        )
    if "DPY-3022" in text:
        return (
            "a column has a time with the name of its zone, which the driver does not"
            f" read: ask for it as TO_CHAR(the column, {_WHOLE} TZR')"
        )
    if "DPY-3007" in text:
        return (
            f"the driver does not read a value ({text.rstrip('.')}): ask for it as"
            " JSON_SERIALIZE(the column) if it is a JSON, or as TO_CHAR(the column)"
        )
    return text or "the driver of Oracle did not say why"
