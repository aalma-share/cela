"""Reads a SQL statement as text: takes out what is not code, for the check to look at.

By hand, since no pattern can: comments go inside comments in some databases, and a
quote that is written twice does not end what it opened.
"""

import re
from collections.abc import Callable

# The letters of Western Europe, which a name may have without quotes.
LETTERS = "\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u00ff"
# With no dot, so that `sys.sql_logins` gives `sql_logins` by itself.
WORD = re.compile(f"[A-Za-z_#@{LETTERS}][A-Za-z_0-9#@${LETTERS}]*")
_LINE_END = re.compile(r"[\r\n]")
# A comment, a text, a quoted name, or what there is between them.
_PIECE = re.compile(r"""(?s)/\*.*?\*/|--[^\r\n]*|'[^']*'|"[^"]*"|[^/\-'"]+|.""")
# Where `one_word` puts the marks: letters to Python, and in no name that is let in.
_MARKS = 0x4E00


class UnclosedError(ValueError):
    """A comment or a quote does not end, or ends where the database may not say so."""


def one_word(name: str) -> str:
    """Returns a quoted name as one word: a dot or a space in it parts nothing.

    Each mark becomes a letter that no name has here, so that no two names become one.
    """
    return re.sub(r"\W", lambda found: chr(_MARKS + ord(found.group())), name) or "_"


def without_end(sql: str) -> str:
    """Returns a statement without what a script ends it with, which servers refuse.

    That is a `;`, or a `/` alone in its line, with any comment after it. What this
    returns is what has to be checked, and what runs.
    """
    pieces, after = _PIECE.findall(sql), ""
    while pieces and (
        _is_comment(pieces[-1])
        or not pieces[-1].strip(" \t\r\n;")
        or (pieces[-1] == "/" and _ends_a_line(pieces[-2:-1]))
    ):
        last = pieces.pop()
        after += "" if _is_comment(last) else last
    left = "".join(pieces)
    ended = left.rstrip(" \t\r\n;")
    return ended if (left[len(ended) :] + after).strip() else sql


def _ends_a_line(before: list[str]) -> bool:
    return "".join(before).rstrip(" \t").endswith(("\n", "\r"))


def _is_comment(piece: str) -> bool:
    return piece.startswith(("--", "/*"))


def as_written(text: str) -> str:
    """Returns a text with names that were made one word, as they were."""
    return re.sub(
        f"[{chr(_MARKS)}-{chr(_MARKS + 0x2FFF)}]",
        lambda found: chr(ord(found.group()) - _MARKS),
        text,
    )


def blank(
    sql: str,
    *,
    brackets: bool,
    nested: bool,
    names: Callable[[str], str] | None = None,
    comments: list[str] | None = None,
    only_comments: bool = False,
) -> str:
    """Returns a statement with each comment, text and quoted name as one space.

    Args:
        sql: the statement.
        brackets: whether `[` opens a quoted name, as in SQL Server.
        nested: whether a comment may have another inside. Where it may not, one that
            does is refused: the database ends it at the first `*/`.
        names: what each quoted name becomes, without its quotes: `str` leaves it as it
            is. With none they are taken out, since a quoted `update` is a column.
        comments: where to leave the text of each comment.
        only_comments: whether the texts and the quoted names stay as they are.

    Raises:
        UnclosedError: it cannot be read for sure.
    """
    quotes, out, at = ("'\"[" if brackets else "'\""), [], 0
    while at < len(sql):
        opens, begins = sql[at : at + 2], at
        if opens == "/*":
            at = end_of_block(sql, at, nested)
        elif opens == "--":
            # One that a lone carriage return ends would hide what follows it.
            ends = _LINE_END.search(sql, at)
            at = ends.start() if ends else len(sql)
        elif sql[at] in quotes:
            closes = "]" if sql[at] == "[" else sql[at]
            at = end_of_quote(sql, at + 1, closes)
            name = sql[begins + 1 : at - 1]
            if only_comments or (closes != "'" and names):
                out.append(sql[begins:at] if only_comments else f" {names(name)} ")
                continue
        else:
            out.append(sql[at])
            at += 1
            continue
        if comments is not None and opens in ("/*", "--"):
            comments.append(sql[begins:at])
        out.append(" ")
    return "".join(out)


def end_of_block(sql: str, at: int, nested: bool) -> int:
    """Returns where a comment that opens with `/*` ends.

    Raises:
        UnclosedError: it does not, or has another inside where it may not.
    """
    depth, at = 1, at + 2
    while at < len(sql):
        pair = sql[at : at + 2]
        if pair == "*/":
            depth, at = depth - 1, at + 2
            if not depth:
                return at
        elif pair == "/*":
            if not nested:
                raise UnclosedError("a comment has another one inside")
            depth, at = depth + 1, at + 2
        else:
            at += 1
    raise UnclosedError("a comment does not end")


def end_of_quote(sql: str, at: int, closes: str) -> int:
    """Returns where a quote ends, from what follows the one that opens it.

    Raises:
        UnclosedError: it does not.
    """
    while at < len(sql):
        if sql[at] != closes:
            at += 1
        elif sql[at + 1 : at + 2] == closes:
            at += 2
        else:
            return at + 1
    raise UnclosedError("a quote does not end")
