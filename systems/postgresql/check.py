"""What a connection of PostgreSQL may ask: one read, of its own database."""

import re
from dataclasses import replace
from typing import Any

from systems.postgresql.text import as_usual
from systems.postgresql.words import POSTGRESQL
from systems.sql import guard
from systems.sql.connect import check_address, check_name
from systems.sql.text import without_end

PORT = "5432"
# What goes before a read to see how it would run, or how it ran. With no quotes, so
# that nothing here can end in another place for the server.
_EXPLAIN = re.compile(
    r"(?i)[\s;]*EXPLAIN\b\s*(?:\([\w\s,]*\)|(?:ANALY[SZ]E\b)?\s*(?:VERBOSE\b)?)"
)
_SHOW = re.compile(r"(?i)[\s;]*SHOW(?:\s+[a-z_][\w.]*){1,3}")
# There they are never of a name, and the check would take them for letters of one.
_OF_OPERATORS = re.compile("[@#]")
# Such as 1_000 and 0b101, which a server older than 16 reads as a number and its name.
_NUMBER = re.compile(
    r"(?<![\w$])(?:0[xX][0-9A-Fa-f_]+|0[oO][0-7_]+|0[bB][01_]+"
    r"|[0-9][0-9_]*(?:[eE][+-]?[0-9][0-9_]*)?)(?![\w$])"
)
# Each is a letter there, and only itself: none is taken for another.
_LETTER = re.compile("[^\x00-\x7f]")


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
    return f"postgresql/{settings['server']}:{port}/{user}", user


def check(request: dict[str, Any], settings: dict[str, Any]) -> str:
    """Returns the verdict on a request: this type only reads.

    Raises:
        RefusedError: it is not a read.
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
    sql = without_end(as_usual(asked.sql))
    shows = sql.rstrip()
    if _SHOW.fullmatch(shows):
        return replace(asked, sql=shows)
    explains = _EXPLAIN.match(sql)
    of = sql[explains.end() :] if explains else sql
    guard.check(_for_the_check(of), POSTGRESQL)
    return replace(asked, sql=sql)


def _for_the_check(sql: str) -> str:
    """Returns a read with what only PostgreSQL writes as the check knows it."""
    return _LETTER.sub("é", _NUMBER.sub("1", _OF_OPERATORS.sub(" ", sql)))
