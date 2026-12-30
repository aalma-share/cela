"""Reads a Db2, in a session that saves nothing."""

import contextlib
import os
import re
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import ibm_db

from base import limit
from base.ran import HIDDEN, call, noted
from base.systems import Outcome
from base.trust import authorities
from systems.db2.check import PORT, login, read
from systems.sql import answer
from systems.sql.answer import NotReachedError
from systems.sql.connect import check_encrypts, password

# Where the driver has the libraries that it encrypts with.
_LIBRARIES = Path(ibm_db.__file__).parent / "clidriver" / "bin"
# The authorities that Windows trusts, for the driver, which does not ask Windows.
_TRUSTED = Path("trusted.pem")
_ENCRYPTION = {
    # How the password goes is what the server says: all of it is encrypted already.
    "checked": (
        f"Security=SSL;SSLServerCertificate={_TRUSTED};"
        "SSLClientHostnameValidation=Basic"
    ),
    # Nobody sees the password, which a server may not take: then it is not sent.
    "none": "Authentication=SERVER_ENCRYPT",
}
# What has a place of its own in the address, which gives no way to write it; the spaces
# that the driver takes off; and the letters that IBM says it does not take.
_NOT_IN_AN_ADDRESS = re.compile(r"[;{}]|[^ -~]|^ | $")
_WHO = "VALUES (SESSION_USER, CURRENT SERVER)"
_MINE = """
WITH mine (name) AS (
    VALUES CAST(SESSION_USER AS VARCHAR(128)), 'PUBLIC'
    UNION ALL
    SELECT g.group
    FROM TABLE(SYSPROC.AUTH_LIST_GROUPS_FOR_AUTHID(SESSION_USER)) AS g
    UNION ALL
    SELECT r.rolename
    FROM TABLE(SYSPROC.AUTH_LIST_ROLES_FOR_AUTHID(SESSION_USER, 'U')) AS r
)
"""
_WRITES = f"""{_MINE}
SELECT
    (
        SELECT COUNT(*)
        FROM SYSCAT.TABAUTH AS t
        INNER JOIN mine AS m ON m.name = t.grantee
        WHERE t.tabschema NOT LIKE 'SYS%'
          AND 'N' <> ANY (
              VALUES t.insertauth, t.updateauth, t.deleteauth, t.controlauth
          )
    )
    + (
        SELECT COUNT(*)
        FROM SYSCAT.DBAUTH AS d
        INNER JOIN mine AS m ON m.name = d.grantee
        WHERE 'N' <> ANY (VALUES d.dbadmauth, d.dataaccessauth)
    )
FROM SYSIBM.SYSDUMMY1
"""
# Apart, since a server may be of before there was any of these.
_WRITES_IN_A_SCHEMA = f"""{_MINE}
SELECT COUNT(*)
FROM SYSCAT.SCHEMAAUTH AS s
INNER JOIN mine AS m ON m.name = s.grantee
WHERE s.schemaname NOT LIKE 'SYS%'
  AND 'N' <> ANY (
      VALUES s.insertinauth, s.updateinauth, s.deleteinauth, s.dataaccessauth
  )
"""
_NO_SUCH_COLUMN = "SQL0206N"
# What the driver writes before what the server said, and after it.
_MAKERS = re.compile(r"^(?:[A-Za-z ]+:)?(?:\s*\[[^\]]*\])+\s*")
_CODE = re.compile(r"\s*SQLCODE=-?[0-9]+\s*$")
_TOO_LONG = ("SQL0952N", "HYT00", "HYT01")
# It does not take the password as it was given.
_IN_THE_CLEAR = re.compile(r'SQL30082N .*reason "17"')
_NOT_PROVEN = ("GSKit", "SSL", "SQL20576N")
_DIGITS_OF_A_REAL = 7
# The driver writes it, of how the letters came to it. The database has none.
_BEFORE_AN_XML = '\ufeff<?xml version="1.0" encoding="UTF-16" ?>'
# How the driver reads the name of a column, which is in UTF-8 as all that comes.
_WINDOWS = "mbcs" if sys.platform == "win32" else "utf-8"
# So that a time comes as the text that it is: one of Python has no 24:00:00, and six
# digits of its seconds where Db2's may have 12.
_AS_TEXT = "MapTimestampDescribe=1;MapTimeDescribe=1;MapDateDescribe=1"


def run(request: dict[str, Any], settings: dict[str, Any], verdict: object) -> Outcome:
    """Runs the read that a request asks for. It only reads, whatever the verdict."""
    del verdict
    asked = read(request)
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
    """Gives a session of a connection's login, that takes back whatever is done in it.

    Raises:
        NotReachedError: there is none, with the reason.
    """
    of, user = login(settings)
    secret = password(of)
    if _NOT_IN_AN_ADDRESS.search(secret):
        raise NotReachedError(
            "its password has a ; or a brace, a letter such as é, or a space at one"
            " end, which the driver of Db2 cannot be given: it has to be changed there"
        )
    encryption = settings["encryption"] or "checked"
    # It finds them by the PATH alone, and with none of them it cannot even sign in.
    its_own = [str(_LIBRARIES / one) for one in (".", "icc64", "amd64.VC12.CRT")]
    path = os.environ.get("PATH", "")
    os.environ["PATH"] = os.pathsep.join([*its_own, path])
    # UTF-8, since a message with an accent is not read in any other.
    os.environ["DB2CODEPAGE"] = "1208"
    if encryption == "checked":
        check_encrypts(settings["server"], int(settings["port"] or PORT))
        _TRUSTED.write_text(authorities(), encoding="ascii")
    # With no limit of its own: with one, the driver spends it whole on the first
    # address of a name that has several, and goes to the next with nothing left.
    before = (
        f"DATABASE={settings['database']};HOSTNAME={settings['server']};"
        f"PORT={settings['port'] or PORT};PROTOCOL=TCPIP;UID={user};PWD="
    )
    after = f";{_ENCRYPTION[encryption]};{_AS_TEXT};"
    more = ("", "", {ibm_db.SQL_ATTR_AUTOCOMMIT: ibm_db.SQL_AUTOCOMMIT_OFF})
    try:
        with noted(call("ibm_db.connect", f"{before}{HIDDEN}{after}", *more)):
            session = ibm_db.connect(f"{before}{secret}{after}", *more)
    except Exception as exc:
        raise NotReachedError(_not_let_in(said(exc))) from None
    try:
        # Read back, since what is not taken back here would stay.
        if ibm_db.autocommit(session) != ibm_db.SQL_AUTOCOMMIT_OFF:
            raise NotReachedError("the driver would save what runs, so nothing ran")
        yield session
    finally:
        # It may be lost already, and then the server takes back what was done.
        with contextlib.suppress(Exception):
            ibm_db.rollback(session)
            ibm_db.close(session)


def ask(session: Any, sql: str, rows: int) -> Outcome:
    """Runs one read that has passed."""
    try:
        with noted(_whole(sql)):
            ran = _ran(session, sql)
            columns = range(ibm_db.num_fields(ran))
            names = [
                ibm_db.field_name(ran, at).encode(_WINDOWS).decode("utf-8")
                for at in columns
            ]
            return answer.brought([(names, _rows(ran, columns))], rows)
    except Exception as exc:
        return Outcome("failed", said(exc))


def _whole(text: str) -> str:
    """Returns a text that the driver takes to its end.

    It counts one for a letter that takes two places, such as an emoji, and leaves out
    as much of the end.
    """
    return text + " " * sum(letter > "\uffff" for letter in text)


def _ran(session: Any, sql: str) -> Any:
    ran = ibm_db.prepare(
        session, _whole(sql), {ibm_db.SQL_ATTR_QUERY_TIMEOUT: limit.left()}
    )
    ibm_db.execute(ran)
    return ran


def _rows(ran: Any, columns: range) -> Iterator[list[Any]]:
    """Gives the rows as the server has them, where the driver alters a value."""
    types = [str(ibm_db.field_type(ran, at)).lower() for at in columns]
    # One of 64 bits, and one with all its digits, call themselves real too.
    short = [
        at
        for at in columns
        if types[at] == "real" and ibm_db.field_precision(ran, at) == _DIGITS_OF_A_REAL
    ]
    while row := ibm_db.fetch_tuple(ran):
        values = list(row)
        for at in short:
            values[at] = answer.real(values[at])
        yield [
            value.removeprefix(_BEFORE_AN_XML) if kind == "xml" and value else value
            for kind, value in zip(types, values, strict=True)
        ]


def who(session: Any) -> list[str]:
    """Returns the lines that say who signed in, where, and what it may do.

    Raises:
        NotReachedError: the server did not say.
    """
    try:
        with noted(_WHO):
            user, database = ibm_db.fetch_tuple(_ran(session, _WHO))
        server = ibm_db.server_info(session)
    except Exception as exc:
        raise NotReachedError(said(exc)) from None
    lines = [
        f"Signed in as {user.strip()}",
        f"{server.DBMS_NAME} {server.DBMS_VER}",
        f"Database {database.strip()}",
    ]
    writes = _writes(session)
    if writes:
        lines.append(
            "This login could also change data there. Cela does not let it, and a"
            " login that only reads would not either"
        )
    elif writes is None:
        lines.append("The server did not say whether this login could also change data")
    return lines


def _writes(session: Any) -> bool | None:
    """Returns whether the login could write, or None if the server does not say."""
    knows = True
    for query in (_WRITES, _WRITES_IN_A_SCHEMA):
        try:
            with noted(query):
                [writes] = ibm_db.fetch_tuple(_ran(session, query))
            if writes:
                return True
        except Exception as exc:
            knows = knows and _NO_SUCH_COLUMN in str(exc)
    return False if knows else None


def said(exc: Exception) -> str:
    """Returns why the server was not read, in its own words where it has some."""
    text = " ".join(_CODE.sub("", _MAKERS.sub("", str(exc))).split())
    if any(code in text for code in _TOO_LONG):
        return "it took too long and was stopped: ask for less, or for a part of it"
    return text or "the driver of Db2 did not say why"


def _not_let_in(text: str) -> str:
    """Returns why it did not sign in, with what may be done, from what was said."""
    if _IN_THE_CLEAR.search(text):
        return (
            "the server only takes the password in the clear, which is never sent so:"
            " the connection needs the server's encrypted port with Encryption checked,"
            f" or the server has to take an encrypted password ({text.rstrip('.')})"
        )
    if any(code in text for code in _NOT_PROVEN):
        return (
            f"the server did not prove who it is: {text.rstrip('.')}. Its certificate"
            " has to be of that name and trusted by this machine. If the connection has"
            " an Encryption, the owner may choose another"
        )
    return text
