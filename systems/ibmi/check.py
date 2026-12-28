"""What a connection of an IBM i may ask: one read, of its own system."""

import re
from dataclasses import replace
from typing import Any

from base.errors import RefusedError
from systems.ibmi.words import IBMI
from systems.sql import guard
from systems.sql.connect import check_address, check_name
from systems.sql.text import as_written, one_word, without_end

# A name of three parts, with each quoted one as a single word, that is no function.
_THREE_PARTS = re.compile(
    r"(?<![\w#@$])[\w#@$]+(?:\s*\.\s*[\w#@$]+){2,}(?!\s*\(|[\w#@$])"
)


def _with(function: str, setting: str, before: int) -> re.Pattern[str]:
    """Returns what finds a function that is given a setting, by its name or place.

    Args:
        before: how many settings it has before that one.
    """
    other = rf"(?:(?!{setting})[^(),])*"
    named = rf"(?:(?!{setting})[^(),=])*=>{other}"
    others = rf"{other}(?:,{other}){{0,{before - 1}}}(?:,{named})*"
    return re.compile(rf"(?i)\b{function}\s*\((?!{others}\))")


_NOT_WITH = (
    (
        # Others count again only for who asks.
        _with("PRESTART_JOB_STATISTICS", "RESET_STATISTICS", 3),
        "PRESTART_JOB_STATISTICS sets to zero the counters that everybody sees, if it"
        " is told to: leave out RESET_STATISTICS, and any parenthesis inside its own",
    ),
    (
        _with("COMPARE_FILE", "RDB2", 4),
        "COMPARE_FILE reads a table of another system, if it is given one: leave out"
        " RDB2, and any parenthesis inside its own",
    ),
)


def check_settings(settings: dict[str, Any]) -> None:
    """Checks a connection's own settings, as its file has them.

    Raises:
        ValueError: what is wrong with them.
    """
    check_address(settings)
    check_name("user", settings["user"])


def login(settings: dict[str, Any]) -> tuple[str, str]:
    """Returns whose password it needs, and its user."""
    user = settings["user"]
    return f"ibmi/{settings['server']}/{user}", user


def check(request: dict[str, Any], settings: dict[str, Any]) -> str:
    """Returns the verdict on a request: this type only reads.

    Raises:
        RefusedError: it is not a read, or not one of this system.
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
    sql = without_end(guard.without_comments(asked.sql, IBMI))
    # As many write a WITH for SQL Server. IBM's driver would take it for no read.
    asked = replace(asked, sql=sql.lstrip("; \t\r\n"))
    guard.check(asked.sql, IBMI)
    _check_tables(asked.sql)
    # A quoted name as one word: a parenthesis in it would look like the end. Db2 does
    # not count the spaces that one ends with.
    named = IBMI.blank(asked.sql, names=lambda name: one_word(name.rstrip()))
    named = guard.folded(named)
    for found, why in _NOT_WITH:
        if found.search(named):
            raise RefusedError(why)
    return asked


def _check_tables(sql: str) -> None:
    """Refuses a table of another system, and what could be one.

    Raises:
        RefusedError: it has one.
    """
    if found := _THREE_PARTS.search(IBMI.blank(sql, names=one_word)):
        raise RefusedError(
            f"{as_written(found.group()).strip()} has three parts, so it could be a"
            " table of another system: here a table is library.table. If it is a"
            " column, give its table an alias"
        )
