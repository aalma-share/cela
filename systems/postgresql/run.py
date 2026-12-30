"""Reads a PostgreSQL, in a transaction that only reads and is always undone."""

import contextlib
import itertools
import re
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import psycopg
from psycopg.adapt import AdaptersMap, Loader
from psycopg.conninfo import conninfo_to_dict

from base import limit
from base.ran import call, noted
from base.systems import Outcome
from base.trust import authorities
from systems.postgresql.check import PORT, login, read
from systems.sql import answer
from systems.sql.answer import NotReachedError
from systems.sql.connect import password

_SIGNS_IN_SECONDS = 30
# The authorities that Windows trusts, for the driver, which does not ask Windows.
_TRUSTED = Path("trusted.pem")
_ENCRYPTION = {
    # How the password goes is what the server says: only it can read it.
    "checked": {"sslmode": "verify-full", "sslrootcert": str(_TRUSTED)},
    # Another could pass for it, and is not given the password as it is. With a file of
    # authorities left for another program, it would look at the certificate.
    "unchecked": {
        "sslmode": "require",
        "sslrootcert": "none.pem",
        "require_auth": "scram-sha-256,md5",
    },
    # Nobody who listens can work it out from what goes.
    "none": {"sslmode": "disable", "require_auth": "scram-sha-256"},
}
# Until the transaction ends and no longer: what is between may give the session to
# others. The check reads a `\` in a text as any other letter.
_AS_IT_HAS_TO_BE = """
SET LOCAL statement_timeout = {milliseconds};
SET LOCAL standard_conforming_strings = on;
SET LOCAL datestyle = 'ISO';
SET LOCAL bytea_output = 'hex';
SET LOCAL extra_float_digits = 3
"""
_IS_IT = """
SELECT
    current_setting('transaction_read_only'),
    current_setting('standard_conforming_strings')
"""
_WHO = """
SELECT session_user, current_setting('server_version'), current_database()
"""
_WRITES = """
SELECT
    current_setting('is_superuser') = 'on'
    OR EXISTS (
        SELECT 1
        FROM pg_catalog.pg_class AS c
        INNER JOIN pg_catalog.pg_namespace AS n ON n.oid = c.relnamespace
        WHERE c.relkind IN ('r', 'p', 'v', 'f')
          AND n.nspname <> 'information_schema'
          AND n.nspname NOT LIKE 'pg\\_%'
          AND has_schema_privilege(n.oid, 'USAGE')
          AND (
              has_table_privilege(c.oid, 'DELETE, TRUNCATE')
              OR has_any_column_privilege(c.oid, 'INSERT, UPDATE')
          )
    )
"""
# A login with enough rights sees how the server gets into another.
_OF_SETTINGS = re.compile(r"(?i)\bpg_(?:show_all_)?settings\b|\bcurrent_setting\b")
_SHOWS = re.compile(r"(?i)[\s;]*SHOW\s+(.+)")
_MAY_HAVE_A_PASSWORD = """
SELECT s.name, s.setting
FROM pg_catalog.pg_settings AS s
WHERE s.name IN (
    'primary_conninfo', 'archive_command', 'restore_command',
    'archive_cleanup_command', 'recovery_end_command', 'ssl_passphrase_command'
)
"""
# What it says is the password.
_SAYS_IT = "ssl_passphrase_command"
# How it gets into another server, as any program of PostgreSQL writes it.
_GETS_IN = "primary_conninfo"
_WITH_IT = (
    *("password", "sslpassword", "oauth_client_secret"),
    *("scram_client_key", "scram_server_key"),
)
# The rest are commands: `password = x`, `--token x`, `//user:x@`, `-u user:x`, and the
# programs that are given one in ways of their own. How else one may be there cannot be
# told.
_WORDS = "(?:pass|password|passwd|passphrase|pwd|secret|token|sig|(?<!ssl)key)"
_A_PASSWORD = re.compile(
    rf"(?i){_WORDS}\s*[=:]|-{_WORDS}\s|//[^/@\s]*:[^/@\s]+@"
    r"|(?<!\S)(?:-u|--user|-[a-z]+u\s)[=\s]*[^:,%\s]+(?:[:,]|%%)\S"
    r"|\b(?:authorization|bearer|sshpass|openssl|7z\w?|mysql\w*|net\s+use)\b"
)
_STOPPED = "57014"
_NO_ENCRYPTION = "server does not support SSL"
_NOT_PROVEN = ("server certificate", "SSL error")
_NOT_PROTECTED = "authentication method requirement"
# What follows is the same again, for each address that the name has.
_EACH_ADDRESS = " Multiple connection attempts failed."
_BYTES, _ANY_OTHER = 17, 0


class _AsWritten(Loader):
    """A value as the server writes it: Python has no infinite date, nor 24:00:00."""

    def load(self, data: Any) -> str:
        return bytes(data).decode("utf-8", errors="replace")


class _Bytes(Loader):
    """The bytes there are. The server writes `\\x` and two digits for each one."""

    def load(self, data: Any) -> bytes:
        return bytes.fromhex(bytes(data[2:]).decode("ascii"))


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
    """Gives a session of a connection's login, in a transaction that only reads.

    Raises:
        NotReachedError: there is none, with the reason.
    """
    of, user = login(settings)
    secret = password(of)
    encryption = settings["encryption"] or "checked"
    if encryption == "checked":
        _TRUSTED.write_text(authorities(), encoding="ascii")
    given = {
        "host": settings["server"],
        "port": settings["port"] or PORT,
        "dbname": settings["database"],
        "user": user,
        "password": secret,
        "connect_timeout": _SIGNS_IN_SECONDS,
        "client_encoding": "utf8",
        "gssencmode": "disable",
        "sslcertmode": "disable",
        "context": SimpleNamespace(adapters=_as_written(), connection=None),
    } | _ENCRYPTION[encryption]
    try:
        with noted(call("psycopg.connect", secret=("password",), **given)):
            session = psycopg.connect(**given)
    except psycopg.Error as exc:
        text = " ".join(str(exc).split()).partition(_EACH_ADDRESS)[0]
        raise NotReachedError(_not_let_in(text)) from None
    try:
        # The driver begins each transaction by it.
        with noted("session.read_only = True"):
            session.read_only = True
        _make_it_read(session)
        yield session
    finally:
        # It may be lost already, and then the server takes back what was done.
        with contextlib.suppress(psycopg.Error):
            session.rollback()
        session.close()


def _as_written() -> AdaptersMap:
    """Returns how each value is read: all as text, but for the bytes."""
    values = AdaptersMap(types=psycopg.adapters.types)
    values.register_loader(_ANY_OTHER, _AsWritten)
    values.register_loader(_BYTES, _Bytes)
    return values


def _make_it_read(session: Any) -> None:
    """Puts the session as the check counts on, and reads it back.

    Raises:
        NotReachedError: the server did not keep it so. Nothing runs.
    """
    try:
        has_to_be = _AS_IT_HAS_TO_BE.format(milliseconds=limit.left() * 1000)
        with noted(has_to_be):
            session.execute(has_to_be)
        with noted(_IS_IT):
            kept = session.execute(_IS_IT).fetchone()
    except psycopg.Error as exc:
        raise NotReachedError(said(exc)) from None
    if kept != ("on", "on"):
        raise NotReachedError("the server did not keep to only reading, so nothing ran")


def ask(session: Any, sql: str, rows: int) -> Outcome:
    """Runs one read that has passed."""
    try:
        if hidden := _shows_a_password(session, sql):
            why = (
                f"{hidden} has a password or a key here, and this login sees it. Each"
                " of the other settings goes alone, such as SHOW work_mem"
            )
            return Outcome("refused", why)
        cursor = session.cursor()
        # Row by row, since the driver would bring all there are. Closed before its
        # end, it has the server stop.
        with noted(sql), contextlib.closing(cursor.stream(sql)) as came:
            first = list(itertools.islice(came, 1))
            names = [column.name for column in cursor.description or ()]
            names = names if first else _columns(session, sql)
            table = [(names, itertools.chain(first, came))] if names else []
            return answer.brought(table, rows)
    except psycopg.Error as exc:
        return Outcome("failed", said(exc))


def _shows_a_password(session: Any, sql: str) -> str | None:
    """Returns the setting with a password that a read would bring, if it has one."""
    shows = _SHOWS.fullmatch(sql)
    if not shows and not _OF_SETTINGS.search(sql):
        return None
    asked = shows[1].lower() if shows else "all"
    with noted(_MAY_HAVE_A_PASSWORD):
        settings = session.execute(_MAY_HAVE_A_PASSWORD).fetchall()
    for name, value in settings:
        if asked in ("all", name) and _has_a_password(name, value):
            return name
    return None


def _has_a_password(name: str, value: str) -> bool:
    if name == _SAYS_IT:
        return bool(value)
    if name != _GETS_IN:
        return bool(_A_PASSWORD.search(value))
    try:
        given = conninfo_to_dict(value)
    except psycopg.Error:
        # Nobody can tell.
        return True
    return any(word in given for word in _WITH_IT)


def _columns(session: Any, sql: str) -> list[str]:
    """Returns the columns of a read that brought no row, which came without them."""
    with noted(call("session.pgconn.prepare", b"", sql.encode())):
        session.pgconn.prepare(b"", sql.encode())
    with noted(call("session.pgconn.describe_prepared", b"")):
        read_as = session.pgconn.describe_prepared(b"")
    return [read_as.fname(at).decode() for at in range(read_as.nfields)]


def who(session: Any) -> list[str]:
    """Returns the lines that say who signed in, where, and what it may do.

    Raises:
        NotReachedError: the server did not say.
    """
    try:
        with noted(_WHO):
            user, version, database = session.execute(_WHO).fetchone()
    except psycopg.Error as exc:
        raise NotReachedError(said(exc)) from None
    lines = [f"Signed in as {user}", f"PostgreSQL {version}", f"Database {database}"]
    try:
        with noted(_WRITES):
            writes = session.execute(_WRITES).fetchone() == ("t",)
    except psycopg.Error:
        lines.append("The server did not say whether this login could also change data")
        return lines
    if writes:
        lines.append(
            "This login could also change data there. Cela does not let it, and a"
            " login that only reads would not either"
        )
    return lines


def said(exc: psycopg.Error) -> str:
    """Returns why the server was not read, in its own words where it has some."""
    if exc.sqlstate == _STOPPED:
        return (
            "the server stopped it: it took too long, or somebody there cancelled it."
            " Ask for less, or for a part of it"
        )
    parts = (exc.diag.message_primary, exc.diag.message_hint)
    text = ". ".join(part.rstrip(".") for part in parts if part)
    return text or " ".join(str(exc).split()) or "the driver did not say why"


def _not_let_in(text: str) -> str:
    """Returns why it did not sign in, with what may be done, from what was said."""
    if _NO_ENCRYPTION in text:
        return (
            "the server does not answer with encryption. If it has to be read so, the"
            " owner chooses none as its Encryption"
        )
    if _NOT_PROTECTED in text:
        return (
            "the server takes the password in a way that does not protect it, and it"
            " is not sent so: the connection needs Encryption checked, or the server"
            f" has to keep that password as SCRAM ({text})"
        )
    if any(part in text for part in _NOT_PROVEN):
        return (
            f"the server did not prove who it is: {text}. Its certificate has to be of"
            " that name and trusted by this machine, or the owner may choose another"
            " Encryption"
        )
    return text
