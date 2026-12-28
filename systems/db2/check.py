"""What a connection of Db2 may ask: one read, of its own server."""

import re
from dataclasses import replace
from typing import Any

from base.errors import RefusedError
from systems.db2.words import DB2
from systems.sql import guard
from systems.sql.connect import check_address, check_name
from systems.sql.text import as_written, one_word, without_end

PORT = "50000"
# A name of three parts, with each quoted one as a single word, that is no function.
_THREE_PARTS = re.compile(
    r"(?<![\w#@$])[\w#@$]+(?:\s*\.\s*[\w#@$]+){2,}(?!\s*\(|[\w#@$])"
)
# An XQuery has a statement in a `sqlquery`, with its prefix or with none, and what it
# is given as numbers could be another that is not seen.
_XQUERY = re.compile(r"(?i)\bXML(?:QUERY|TABLE|EXISTS)\b")
_STATEMENT = re.compile(r"(?i)sqlquery")
_HEXADECIMAL = re.compile(r"""(?i)"[^"]*"|'[^']*'|((?<![\w$#@])[ubg]?x')""")


def check_settings(settings: dict[str, Any]) -> None:
    """Checks a connection's own settings, as its file has them.

    Raises:
        ValueError: what is wrong with them.
    """
    check_address(settings)
    check_name("database", settings["database"])
    check_name("user", settings["user"])


def login(settings: dict[str, Any]) -> tuple[str, str]:
    """Returns whose password it needs, and its user."""
    user, port = settings["user"], settings["port"] or PORT
    return f"db2/{settings['server']}:{port}/{user}", user


def check(request: dict[str, Any], settings: dict[str, Any]) -> str:
    """Returns the verdict on a request: this type only reads.

    Raises:
        RefusedError: it is not a read, or not one of this server.
    """
    del settings
    read(request)
    return "read"


def read(request: dict[str, Any]) -> guard.Asked:
    """Returns the read that a request asks for, once it passes.

    Raises:
        RefusedError: it does not.
    """
    asked = guard.asked(request)
    asked = replace(asked, sql=without_end(guard.without_comments(asked.sql, DB2)))
    guard.check(asked.sql, DB2)
    if _XQUERY.search(DB2.blank(asked.sql)) and (
        _STATEMENT.search(asked.sql)
        or any(found[1] for found in _HEXADECIMAL.finditer(asked.sql))
    ):
        raise RefusedError(
            "an XQuery goes with no sqlquery, nor with a text written in hexadecimal"
            " beside it: both may have a statement that is not looked into here"
        )
    _check_tables(asked.sql)
    return asked


def _check_tables(sql: str) -> None:
    """Refuses a table of another server, and what could be one.

    Where a name is a table, and not a column, is not looked into: it would take all the
    grammar of Db2.

    Raises:
        RefusedError: it has one.
    """
    body = DB2.blank(sql, names=one_word)
    if found := _THREE_PARTS.search(body):
        raise RefusedError(
            f"{as_written(found.group()).strip()} has three parts, so it could be a"
            " table of another server: here a table is schema.table. If it is a column,"
            " give its table an alias"
        )
    if "@" in body:
        raise RefusedError(
            "in some databases a name with @ is a table of another server: if it is"
            ' only a letter of the name, write it in quotes, as in "A@B"'
        )
