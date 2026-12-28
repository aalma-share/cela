"""What a connection of SQL Server may ask: one read, of its own server."""

import re
from dataclasses import dataclass
from typing import Any

from base.errors import RefusedError
from systems.sql import guard
from systems.sql.connect import check_name
from systems.sql.text import as_written, one_word
from systems.sqlserver.words import PROCEDURES, TSQL

# What a connection string reads as one more setting has no place in any of these.
_SERVER = re.compile(
    r"[A-Za-z0-9](?:[A-Za-z0-9._-]{0,251}[A-Za-z0-9])?"
    r"(?:\\[A-Za-z0-9_$#]{1,16}|,[0-9]{1,5})?"
)
# A name of several parts, with each quoted one as a single word. A part may be missing,
# as in `db..t`, or be a lone `*`, and no name has a `*` inside: `t.a*1.0` is two.
_DOTTED = re.compile(r"(?<![\w#@$])[\w#@$]+(?:\s*\.\s*(?:[\w#@$]+|\*)?)+")
_VALUE = r"(?:@\w+\s*+=\s*+)?(?:N?'(?:[^']|'')*'|-?[0-9]+|[A-Za-z_]\w*|\[[^\]]*\])"
_EACH_VALUE = re.compile(rf"(?:(@\w+)\s*+=\s*+)?({_VALUE})")
_SCHEMA = r"(?:sys|dbo|\[sys\]|\[dbo\])?"
# With the database it is called in, if any: `other.sys.sp_help`, `other..sp_help`. It
# takes all the blanks at once (`*+`): shared among several `\s*` in every way they can
# be, a long run of them takes hours.
_PROCEDURE = re.compile(
    r"\s*+(?:EXEC(?:UTE)?\s++)?"
    rf"(?:(?P<database>\w+|\[[^\]]+\])\s*+\.(?=\s*+{_SCHEMA}\s*+\.))?"
    rf"(?:\s*+{_SCHEMA}\s*+\.)?\s*+(?P<name>sp_\w+|\[sp_\w+\])"
    rf"(?:\s++(?P<values>{_VALUE}(?:\s*+,\s*+{_VALUE})*))?\s*+;?\s*+",
    re.IGNORECASE,
)
# The rest of what sp_spaceused takes is @updateusage, by any spelling, and it writes.
_SPACE_USED = ("@objname", "@mode", "@oneresultset")
# Each has a column that may have a password, which words.py keeps out by its name.
_WITH_PASSWORDS = re.compile(
    r"(?i)\b(?:sys\s*\.\s*servers|mssubscription_properties|sys(?:merge)?publications"
    r"|ms(?:distribution|merge|logreader|snapshot|qreader)_agents)\b"
)
_COUNT = re.compile(r"\(\s*\*\s*\)")


@dataclass(frozen=True)
class Read:
    """One read of the server, once it has passed.

    Attributes:
        procedure: the procedure it calls, in small letters, or None for a SELECT.
    """

    sql: str
    procedure: str | None
    rows: int


def check_settings(settings: dict[str, Any]) -> None:
    """Checks a connection's own settings, as its file has them.

    Raises:
        ValueError: what is wrong with them.
    """
    if not _SERVER.fullmatch(settings["server"]):
        raise ValueError(
            "server is its name, such as sql.example.com, with \\INSTANCE or ,port"
            " after it when it has one"
        )
    check_name("database", settings["database"])
    if settings["user"] is not None:
        check_name("user", settings["user"])


def login(settings: dict[str, Any]) -> tuple[str, str] | None:
    """Returns whose password it needs, and its user. None with the Windows session."""
    user = settings["user"]
    return (f"sqlserver/{settings['server']}/{user}", user) if user else None


def check(request: dict[str, Any], settings: dict[str, Any]) -> str:
    """Returns the verdict on a request: this type only reads.

    Raises:
        RefusedError: it is not a read, or not one of this server.
    """
    read(request, settings)
    return "read"


def read(request: dict[str, Any], settings: dict[str, Any]) -> Read:
    """Returns the read that a request asks for, once it passes.

    Raises:
        RefusedError: it does not.
    """
    asked = guard.asked(request)
    sql = guard.without_comments(asked.sql, TSQL)
    guard.check_text(sql, TSQL)
    if called := _procedure(sql):
        return Read(*called, asked.rows)
    guard.check(sql, TSQL)
    _check_columns(sql)
    _check_reach(sql, settings["linked_servers"] or [])
    return Read(sql, None, asked.rows)


def _procedure(sql: str) -> tuple[str, str] | None:
    """Returns the call of a procedure and its name, when it is one that only reads.

    The call says `sys`, so that it is the server's own and not another with its name,
    and each bare word in it is a text: `sp_who SHUTDOWN` would be two statements.

    Raises:
        RefusedError: it calls one that is not, or with something else.
    """
    called = re.search(r"(?i)^\s*(?:EXEC(?:UTE)?|sp_\w+)\b", TSQL.blank(sql))
    if called is None:
        return None
    found = _PROCEDURE.fullmatch(sql)
    # In capitals first: a long `s` is an `s` only there.
    name = found["name"].strip("[]").upper().lower() if found else ""
    if name.upper() not in PROCEDURES:
        raise RefusedError(
            "a procedure can do anything, so only these are called, with plain values:"
            f" {', '.join(sorted(PROCEDURES)).lower()}"
        )
    database = found["database"]
    values = _EACH_VALUE.findall(found["values"] or "")
    if name == "sp_spaceused" and any(
        to.lower() not in _SPACE_USED if to else at for at, (to, _) in enumerate(values)
    ):
        raise RefusedError(
            "sp_spaceused takes only the table here, and @oneresultset: with"
            " @updateusage it writes"
        )
    given = ", ".join(f"{to} = {_text(x)}" if to else _text(x) for to, x in values)
    return f"EXEC {database + '.' if database else ''}sys.{name} {given}", name


def _text(value: str) -> str:
    """Returns what a procedure is given, as a text when it is a bare word."""
    if re.fullmatch(r"(?is)N?'.*'|-?[0-9]+|NULL|DEFAULT", value):
        return value
    return "N'" + value.strip("[]").replace("'", "''") + "'"


def _check_columns(sql: str) -> None:
    """Refuses every column of a table of the server when one may have a password.

    Raises:
        RefusedError: it asks for them.
    """
    named = guard.folded(TSQL.blank(sql, names=str))
    found = _WITH_PASSWORDS.search(named)
    if found and "*" in _COUNT.sub("", TSQL.blank(sql)):
        raise RefusedError(
            f"name the columns you want of {found.group()}: one of them may have a"
            " password, and that one does not come"
        )


def _check_reach(sql: str, linked_servers: list[str]) -> None:
    """Refuses a name of four parts, which is of another server, unless it is listed.

    Raises:
        RefusedError: it is not listed.
    """
    listed = {one_word(name).lower() for name in linked_servers}
    for found in _DOTTED.finditer(TSQL.blank(sql, names=one_word)):
        parts = [part.strip() for part in found.group().split(".")]
        while parts[-1] in ("", "*"):
            parts.pop()
        if len(parts) > 3 and parts[0].lower() not in listed:
            name = as_written(found.group()).strip()
            raise RefusedError(
                f"{name} begins with a linked server that this connection does not"
                " read. If it has a list of them, only the owner adds one, in the page."
                " If it is a column, give its table an alias"
            )
