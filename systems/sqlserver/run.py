"""Reads a SQL Server, in a session that saves nothing."""

import contextlib
import datetime
import re
from collections.abc import Iterator
from dataclasses import replace
from typing import Any

import mssql_python

from base import limit
from base.ran import call, noted
from base.request import MAX_ANSWER_BYTES
from base.systems import Outcome
from systems.sql import answer
from systems.sql.answer import NotReachedError
from systems.sql.connect import password
from systems.sqlserver.check import Read, login, read

_SIGN_IN_SECONDS = 15
# What each session begins with. TEXTSIZE is where the server cuts a value and does not
# say it: more than fits in an answer, which does say it. A letter may be two bytes for
# it and one in an answer.
_BEGINS = (
    f"SET QUOTED_IDENTIFIER ON; SET ANSI_NULLS ON; SET TEXTSIZE {2 * MAX_ANSWER_BYTES}"
)
# What lets a session in, with a login or with the token of Azure.
_SECRET = ("pwd", "attrs_before")
_ENCRYPTION = {
    "checked": "Encrypt=yes;TrustServerCertificate=no",
    "unchecked": "Encrypt=yes;TrustServerCertificate=yes",
    "none": "Encrypt=no",
}
_WHO = """
SELECT SUSER_SNAME(), CONVERT(varchar(40), CONNECTIONPROPERTY('auth_scheme')),
       CONVERT(varchar(128), SERVERPROPERTY('Edition')),
       CONVERT(varchar(128), SERVERPROPERTY('ProductVersion')), DB_NAME(),
       (SELECT MAX(HAS_PERMS_BY_NAME(DB_NAME(), 'DATABASE', p.name))
        FROM (VALUES ('INSERT'), ('UPDATE'), ('DELETE'), ('ALTER')) AS p (name))
"""
_DATABASES = "SELECT name FROM sys.databases WHERE HAS_DBACCESS(name) = 1 ORDER BY name"
_SHOWN_DATABASES = 20
# What the driver writes before what the server said.
_MAKERS = re.compile(r"^(?:\s*\[[^\]]*\])+\s*")
_TOO_LONG = {"HYT00", "HYT01"}
# What the driver says of a `real`, and of a time with all the digits it may have.
_REAL_BITS = 24
_SEVENTH = 7
_TIMES = (datetime.datetime, datetime.time, datetime.date)
_NAMED = 5
# What every server calls the only column of FOR XML and of FOR JSON, whose text comes
# in a row for each 2,033 letters.
_BY_PIECES = {
    "XML_F52E2B61-18A1-11d1-B105-00805F49916B",
    "JSON_F52E2B61-18A1-11d1-B105-00805F49916B",
}


def run(request: dict[str, Any], settings: dict[str, Any], verdict: object) -> Outcome:
    """Runs the read that a request asks for. It only reads, whatever the verdict."""
    del verdict
    asked = read(request, settings)
    try:
        with connected(settings) as session:
            return ask(session, asked)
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
    """Gives a session of a connection's login.

    Raises:
        NotReachedError: there is none, with the reason.
    """
    secret: dict[str, str] = {}
    signs_in, whose = "Trusted_Connection=yes;", login(settings)
    if whose:
        of, user = whose
        signs_in, secret = "", {"uid": user, "pwd": password(of)}
    address = (
        f"Server=tcp:{settings['server']};Database={settings['database']};{signs_in}"
        f"{_ENCRYPTION[settings['encryption'] or 'checked']}"
    )
    with opened(address, **secret) as session:
        yield session


@contextlib.contextmanager
def opened(address: str, **more: Any) -> Iterator[Any]:
    """Gives a session that takes back whatever was done in it.

    Raises:
        NotReachedError: the server was not reached, or did not let in.
    """
    # Each request is a process of its own, so no session is kept for another.
    mssql_python.pooling(enabled=False)
    try:
        given = {"autocommit": False, "timeout": _SIGN_IN_SECONDS} | more
        with noted(call("mssql_python.connect", address, secret=_SECRET, **given)):
            session = mssql_python.connect(address, **given)
        session.timeout = limit.left()
        with noted(_BEGINS):
            session.cursor().execute(_BEGINS)
    except mssql_python.Error as exc:
        raise NotReachedError(said(exc)) from None
    try:
        yield session
    finally:
        # It may be lost already, and then the server takes back what was done.
        with contextlib.suppress(mssql_python.Error):
            session.rollback()
            session.close()


def ask(session: Any, asked: Read) -> Outcome:
    """Runs one read that has passed."""
    cut: set[str] = set()
    try:
        with noted(asked.sql):
            # Not prepared: the server is sent the text that was checked, and no other.
            cursor = session.cursor().execute(asked.sql, use_prepare=False)
            columns = {column[0] for column in cursor.description or ()}
            # sp_helptext brings a line of the code in each row, with its own end.
            if asked.procedure == "sp_helptext" or columns & _BY_PIECES:
                return answer.joined(row[0] for row in cursor)
            outcome = answer.brought(_parts(cursor, cut, asked.procedure), asked.rows)
            # What was not asked for is left there: the server stops sending it.
            cursor.close()
    except mssql_python.Error as exc:
        return Outcome("failed", said(exc))
    except UnicodeDecodeError:
        why = (
            "a text has half of a character, such as an emoji that LEFT or SUBSTRING"
            " cut in two: ask for it without cutting it there"
        )
        return Outcome("failed", why)
    if not cut:
        return outcome
    names = ", ".join(sorted(cut)[:_NAMED]) + (" and others" * (len(cut) > _NAMED))
    why = (
        "a time comes with six digits of its seconds, and may have a seventh in"
        f" {names}: CONVERT(varchar(40), the column, 121) brings it"
    )
    return replace(outcome, why=f"{outcome.why}. Also, {why}" if outcome.why else why)


def _parts(
    cursor: Any, cut: set[str], procedure: str | None
) -> Iterator[tuple[list[str], Any]]:
    """Gives each table that a read brought: a procedure may bring several."""
    while True:
        if cursor.description:
            yield [column[0] for column in cursor.description], _rows(cursor, cut)
        # To look for another brings all that is left of this one, however much it is.
        if procedure is None or not cursor.nextset():
            return


def _rows(cursor: Any, cut: set[str]) -> Iterator[list[Any]]:
    """Gives the rows as the server has them, where the driver alters a value.

    Args:
        cursor: what brings them.
        cut: where to leave the columns whose times may have lost a digit, since those
            of Python have six. In a sql_variant nobody says how many there were.
    """
    about = list(enumerate(cursor.description))
    reals = [at for at, each in about if each[1] is float and each[4] == _REAL_BITS]
    times = [
        (at, each[0] or f"column {at + 1}")
        for at, each in about
        if each[5] == _SEVENTH or each[1] not in _TIMES
    ]
    for row in cursor:
        values = list(row)
        for at in reals:
            values[at] = answer.real(values[at])
        cut |= {name for at, name in times if isinstance(values[at], _TIMES[:2])}
        yield values


def who(session: Any) -> list[str]:
    """Returns the lines that say who signed in, where, and what it may do.

    Raises:
        NotReachedError: the server did not say.
    """
    try:
        with noted(_WHO):
            user, scheme, edition, version, database, writes = (
                session.cursor().execute(_WHO).fetchone()
            )
        with noted(_DATABASES):
            names = [row[0] for row in session.cursor().execute(_DATABASES)]
    except mssql_python.Error as exc:
        raise NotReachedError(said(exc)) from None
    shown = ", ".join(names[:_SHOWN_DATABASES])
    if len(names) > _SHOWN_DATABASES:
        shown += f" and {len(names) - _SHOWN_DATABASES} more"
    lines = [
        f"Signed in as {user}" + (f" ({scheme})" if scheme else ""),
        f"SQL Server {version}, {edition}",
        f"Database {database}. It can open: {shown}",
    ]
    if writes:
        lines.append(
            "This login could also change data there. Cela does not let it, and a login"
            " that only reads would not either"
        )
    return lines


def said(exc: Exception) -> str:
    """Returns why the server was not read, in its own words where it has some."""
    state, code = getattr(exc, "sqlstate", None), getattr(exc, "native_error", None)
    text = _MAKERS.sub("", getattr(exc, "ddbc_error", "") or str(exc)).strip()
    if state in _TOO_LONG:
        return "it took too long and was stopped: ask for less, or for a part of it"
    if text.startswith("SSL Provider"):
        return (
            f"the server did not prove who it is: {text.rstrip('.')}. Its certificate"
            " has to be of that name and trusted by this machine. If the connection has"
            " an Encryption, the owner may choose another"
        )
    return f"{text} ({code})" if code and code > 0 else text
