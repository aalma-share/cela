"""What a connection of Oracle may ask: one read, of its own database."""

import re
from dataclasses import replace
from typing import Any

from base.errors import RefusedError
from systems.oracle.words import ORACLE, WITH_CODE
from systems.sql import guard
from systems.sql.connect import check_address, check_name
from systems.sql.text import as_written, one_word, without_end

PORT = "1521"
# The other way that Oracle has to write a text, `q'[it's]'`, after what could have one
# inside. The last is one that was not read whole.
_OTHER_TEXT = re.compile(
    r"""(?sx)
    /\*.*?(?:\*/|(?P<open>\Z)) | --[^\r\n]* | '[^']*' | "[^"]*"
    | (?<![\w$#]) (?P<national>[nN]?) [qQ]'
        (?: \[(?P<a>.*?)\] | \{(?P<b>.*?)\} | \((?P<c>.*?)\) | <(?P<d>.*?)>
        | (?P<mark>[^\s\[{(<]) (?P<e>.*?) (?P=mark) )'
    | (?<![\w$#]) (?P<odd>[nN]?[qQ]')
    """
)
# The name after an `@`, with each quoted one as a single word. It may have a domain,
# and a second `@` says by which connection it goes.
_PART = r"[\w$#]+(?:\s*\.\s*[\w$#]+)*"
_LINK = re.compile(rf"@\s*({_PART}(?:\s*@\s*{_PART})?)?")
# A number of one of the two kinds of its own: `0.1f`, `2d`.
_FLOAT = re.compile(
    r"(?i)(?<![\w$#.])((?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:e[+-]?[0-9]+)?)[fd]\b"
)
# In quotes too, where it is not a word of a read but still takes a number.
_NEXT = re.compile(r"(?i)\.\s*NEXTVAL\b")
_GETS_CODE = re.compile(
    r"(?i)\b(GET_(?:DEPENDENT_|GRANTED_)?DDL)\b(?:\s*\(\s*'(\w+)'\s*,)?"
)
# What an XQuery reads by a name in a text, which no word of the statement says.
_XQUERY = re.compile(r"(?i)\bXML(?:QUERY|TABLE|EXISTS)\b")
_BY_NAME = re.compile(r"(?i)oradb:|:view\s*\(|\b(?:collection|doc)\s*\(")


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
    return f"oracle/{settings['server']}:{port}/{user}", user


def check(request: dict[str, Any], settings: dict[str, Any]) -> str:
    """Returns the verdict on a request: this type only reads.

    Raises:
        RefusedError: it is not a read, or not one of this database.
    """
    read(request, settings)
    return "read"


def read(request: dict[str, Any], settings: dict[str, Any]) -> guard.Asked:
    """Returns the read that a request asks for, once it passes.

    Raises:
        RefusedError: it does not.
    """
    asked = guard.asked(request)
    # What is checked is what runs, so what is read wrong here could only be refused.
    sql = without_end(_OTHER_TEXT.sub(_as_usual, asked.sql))
    asked = replace(asked, sql=sql)
    # Apart from what goes before it: `USER$@LINK` is USER$ too.
    guard.check(_FLOAT.sub(r"\1 ", asked.sql).replace("@", " @ "), ORACLE)
    _check_links(asked.sql, settings["database_links"] or [])
    named = ORACLE.blank(asked.sql, names=one_word)
    if _NEXT.search(named):
        raise RefusedError(
            "NEXTVAL takes a number of the sequence, which nothing gives back: CURRVAL"
            " and ALL_SEQUENCES only read"
        )
    # One that is only in a text is being looked for, not called.
    for found in _GETS_CODE.finditer(asked.sql if _GETS_CODE.search(named) else ""):
        if (found[2] or "").upper() not in WITH_CODE:
            raise RefusedError(
                f"{found[1]} goes as {found[1]}('TABLE', 'THE NAME', 'THE SCHEMA'), of"
                f" one of these: {', '.join(sorted(WITH_CODE))}. A user, a role or a"
                " link has its password there"
            )
    if _XQUERY.search(ORACLE.blank(asked.sql)) and _BY_NAME.search(asked.sql):
        raise RefusedError(
            "an XQuery that opens a table or a document by its name is not looked into"
            " here: give it what it reads with PASSING"
        )
    return asked


def _as_usual(found: re.Match[str]) -> str:
    """Returns a text written as `q'[it's]'` as any other is: `'it''s'`.

    Raises:
        RefusedError: it has no end.
    """
    if found["open"] is not None:
        raise RefusedError("a comment does not end")
    if found["odd"]:
        raise RefusedError("a text that begins with q' does not end")
    if found["national"] is None:
        return found.group()
    inside = next(x for x in found.group(*"abcde") if x is not None)
    return f"{found['national']}'{inside.replace(chr(39), chr(39) * 2)}'"


def _check_links(sql: str, database_links: list[str]) -> None:
    """Refuses a link to another database, unless it is listed.

    Raises:
        RefusedError: it is not listed.
    """
    listed = {name.strip().upper() for name in database_links}
    for found in _LINK.finditer(ORACLE.blank(sql, names=one_word)):
        if found[1] is None or _plain(found[1]) not in listed:
            name = as_written(found[1] or "").strip()
            raise RefusedError(
                f"@{name} is a link to another database, and this connection does not"
                " have it on its list: only the owner adds one, in the page"
            )


def _plain(name: str) -> str:
    """Returns a name as the database keeps it, with no space between its parts."""
    return as_written("".join(name.split())).upper()
