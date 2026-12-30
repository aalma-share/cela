"""Reads an IBM i by IBM's own driver, which is of Java and takes nothing but reads."""

import contextlib
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import jpype

from base import limit
from base.ran import HIDDEN, call, noted
from base.systems import Outcome
from systems.ibmi.check import login, read
from systems.sql import answer
from systems.sql.answer import NotReachedError
from systems.sql.connect import encrypts, password

_SIGNS_IN_SECONDS = 30
# The port that takes the password with encryption: the same on every IBM i.
_ENCRYPTS = 9476
# The driver's folder, where its own Python is too.
_DRIVER = Path(sys.prefix).parent
_JAR = _DRIVER / "jt400.jar"
_JAVA = _DRIVER / "java" / "bin" / "server" / "jvm.dll"
_STARTS_WITH = (
    # It would ask for a password in a window that nobody sees, and wait.
    "-Djava.awt.headless=true",
    "-Dcom.ibm.as400.access.AS400.guiAvailable=false",
    # Whom Windows trusts, in the place of the list that a Java brings.
    "-Djavax.net.ssl.trustStore=NONE",
    "-Djavax.net.ssl.trustStoreType=Windows-ROOT",
    "-Xmx512m",
)
_ASKS = {
    "access": "read only",
    "prompt": "false",
    "naming": "sql",
    # What is written to a journaled table is undone, and to another is not let in.
    "transaction isolation": "read uncommitted",
    # Its own way is to refuse a read by how long it thinks that it will take.
    "query timeout mechanism": "cancel",
    "login timeout": str(_SIGNS_IN_SECONDS),
    # One of the system's own has two digits for the year.
    "date format": "iso",
    "time format": "iso",
    "decimal separator": ".",
}
_WHO = "SELECT SESSION_USER, CURRENT SERVER FROM SYSIBM.SYSDUMMY1"
_RIGHTS = """
SELECT special_authorities
FROM QSYS2.USER_INFO
WHERE authorization_name = SESSION_USER
"""
_OF_ALL = "*ALLOBJ"
# As Java numbers them: BINARY, VARBINARY, LONGVARBINARY, BLOB and ROWID.
_ARE_BYTES = {-2, -3, -4, 2004, -8}
# The system's own tools show the same signs.
_NOT_OF_ITS_TYPE = "+++++ (what is there is not of its type)"
# What the driver says of those that it could not read: one half of a byte is no digit.
_NO_DIGIT = "nibble"
_CUT = "+++++ (a text with a character cut in half)"
_STOPPED = ("57014", "HY008")
_NOT_PROVEN = ("PKIX", "SSL", "certificate")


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
    encrypted = (settings["encryption"] or "checked") == "checked"
    if encrypted:
        _check_encrypts(settings["server"])
    starts()
    given = jpype.JClass("java.util.Properties")()
    asks = {"user": user, "password": secret, **_ASKS}
    asks["secure"] = str(encrypted).lower()
    for name, value in asks.items():
        given.setProperty(name, value)
    driver = jpype.JClass("com.ibm.as400.access.AS400JDBCDriver")()
    address, shown = f"jdbc:as400://{settings['server']}", asks | {"password": HIDDEN}
    try:
        with noted(call("AS400JDBCDriver.connect", address, shown)):
            session = driver.connect(address, given)
        with noted("session.setAutoCommit(False)"):
            session.setAutoCommit(False)
    except jpype.JException as exc:
        raise NotReachedError(_not_let_in(said(exc))) from None
    try:
        # Read back, since what is not taken back here would stay.
        if not session.isReadOnly() or session.getAutoCommit():
            raise NotReachedError("the driver would not only read, so nothing ran")
        yield session
    finally:
        # It may be lost already, and then the system takes back what was done.
        with contextlib.suppress(jpype.JException):
            session.rollback()
            session.close()


def _check_encrypts(server: str) -> None:
    """Checks that a system takes a password with encryption, before its driver tries.

    Raises:
        NotReachedError: it does not, or nobody is there.
    """
    try:
        if encrypts(server, _ENCRYPTS):
            return
        why = "what answers there has no encryption"
    except OSError as exc:
        why = str(exc)
    raise NotReachedError(
        f"{server} does not take a password with encryption on port {_ENCRYPTS}, the"
        f" one that every IBM i has for it: {why}. If this machine reaches it and it"
        " has no encryption, the owner chooses none as its Encryption"
    )


def starts() -> None:
    """Starts the driver's own Java, with the driver in it.

    Raises:
        NotReachedError: it did not start.
    """
    java = (str(_JAVA), *_STARTS_WITH)
    more = {"classpath": [str(_JAR)], "convertStrings": True}
    try:
        with noted(call("jpype.startJVM", *java, **more)):
            jpype.startJVM(*java, **more)
    except (OSError, RuntimeError) as exc:
        raise NotReachedError(f"its Java did not start: {exc}") from None


def ask(session: Any, sql: str, rows: int) -> Outcome:
    """Runs one read that has passed."""
    try:
        statement = session.createStatement()
        # Or it would change what is between braces before it goes.
        statement.setEscapeProcessing(False)
        statement.setQueryTimeout(limit.left())
        with noted(sql):
            came = statement.executeQuery(sql)
            about = came.getMetaData()
            columns = range(1, about.getColumnCount() + 1)
            names = [about.getColumnLabel(at) for at in columns]
            return answer.brought([(names, _rows(came, about, columns))], rows)
    except jpype.JException as exc:
        return Outcome("failed", said(exc))


def _rows(came: Any, about: Any, columns: range) -> Iterator[list[Any]]:
    are_bytes = [about.getColumnType(at) in _ARE_BYTES for at in columns]
    read_by = [came.getBytes if one else came.getString for one in are_bytes]
    while came.next():
        yield [
            _value(came, at, gives) for at, gives in zip(columns, read_by, strict=True)
        ]


def _value(came: Any, at: int, gives: Callable[[int], Any]) -> Any:
    """Returns one value of a row, as an answer has it."""
    try:
        value = gives(at)
    except UnicodeDecodeError:
        return _CUT
    except jpype.JException as exc:
        if _NO_DIGIT not in said(exc):
            raise
        return _NOT_OF_ITS_TYPE
    if value is None:
        # Of some the system itself says that they are none, and the driver does not.
        return None if came.wasNull() else _NOT_OF_ITS_TYPE
    return value if isinstance(value, str) else bytes(value)


def who(session: Any) -> list[str]:
    """Returns the lines that say who signed in, where, and what it may do.

    Raises:
        NotReachedError: the system did not say.
    """
    try:
        [[user, system]] = _read(session, _WHO)
        version = session.getMetaData().getDatabaseProductVersion()
    except jpype.JException as exc:
        raise NotReachedError(said(exc)) from None
    lines = [f"Signed in as {user}", f"IBM i {version}", f"System {system}"]
    try:
        rights = _read(session, _RIGHTS)
    except jpype.JException:
        rights = []
    if any(_OF_ALL in (one or "") for [one] in rights):
        lines.append(
            "This login could also change data there. Cela does not let it, and a"
            " login that only reads would not either"
        )
    else:
        lines.append(
            "Whether this login could also change data is not known: on an IBM i most"
            " of them can. Cela does not let it"
        )
    return lines


def _read(session: Any, query: str) -> list[list[Any]]:
    with noted(query):
        came = session.createStatement().executeQuery(query)
        about = came.getMetaData()
        return list(_rows(came, about, range(1, about.getColumnCount() + 1)))


def said(exc: Any) -> str:
    """Returns why the system was not read, in its own words where it has some."""
    if str(getattr(exc, "getSQLState", str)()) in _STOPPED:
        return (
            "the system stopped it: it took too long, or somebody there cancelled it."
            " Ask for less, or for a part of it"
        )
    text = " ".join(str(exc.getMessage() or "").split())
    return text or "the driver of the IBM i did not say why"


def _not_let_in(text: str) -> str:
    """Returns why it did not sign in, with what may be done, from what was said."""
    if any(part in text for part in _NOT_PROVEN):
        return (
            f"the server did not prove who it is: {text.rstrip('.')}. Its certificate"
            " has to be trusted by this machine, or the owner may choose another"
            " Encryption"
        )
    return text
