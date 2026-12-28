"""Writes a statement of PostgreSQL as the other databases also write it.

PostgreSQL has three ways to write a text: `'it''s'`, `E'it\\'s'` and `$$it's$$`. A
check that knew only the first would take code for text, or text for code. So the other
two are written as the first, the comments go, and what is checked is what runs.
"""

import re

from base.errors import RefusedError
from systems.sql.text import UnclosedError, end_of_block, end_of_quote

# Whatever is not plain ASCII is a letter there.
_LETTER = "A-Za-z_\x80-\U0010ffff"
_NAME = re.compile(rf"[{_LETTER}][{_LETTER}0-9$]*")
_DOLLARS = re.compile(rf"\$(?:[{_LETTER}][{_LETTER}0-9]*)?\$")
_LINE = re.compile(r"--[^\r\n]*")
_ESCAPED = re.compile(r"(?s)'((?:[^'\\]|\\.|'')*)'")


def as_usual(sql: str) -> str:
    """Returns a statement with no comments, and with every text between plain quotes.

    Raises:
        RefusedError: it cannot be read for sure.
    """
    out, at, escaped = [], 0, False
    try:
        while at < len(sql):
            piece, at = _next(sql, at)
            # Looked at in what is sent, where a comment is a blank and each text has
            # plain quotes: the server joins the two, and reads escapes in both.
            if escaped and piece.startswith("'"):
                raise RefusedError(
                    "a text that begins with E' goes on in the one after it: join them"
                    " with ||"
                )
            escaped = piece.startswith("E'") or (escaped and piece.isspace())
            out.append(piece)
    except UnclosedError as exc:
        raise RefusedError(str(exc)) from None
    return "".join(out)


def _next(sql: str, at: int) -> tuple[str, int]:
    """Returns the piece that begins there, as usual, and where the next one does."""
    if sql.startswith("/*", at):
        return " ", end_of_block(sql, at, nested=True)
    if found := _LINE.match(sql, at):
        return " ", found.end()
    if sql[at] in "'\"":
        ends = end_of_quote(sql, at + 1, sql[at])
        return sql[at:ends], ends
    if found := _DOLLARS.match(sql, at):
        ends = sql.find(found.group(), found.end())
        if ends < 0:
            raise UnclosedError(f"a text that begins with {found.group()} does not end")
        inside = sql[found.end() : ends].replace("'", "''")
        return f"'{inside}'", ends + len(found.group())
    if found := _NAME.match(sql, at):
        if found.group() in "eE" and sql.startswith("'", found.end()):
            return _escaped(sql, found.end())
        return found.group(), found.end()
    return sql[at], at + 1


def _escaped(sql: str, at: int) -> tuple[str, int]:
    """Returns a text with escapes, with each quote inside written twice."""
    found = _ESCAPED.match(sql, at)
    if not found:
        raise UnclosedError("a text that begins with E' does not end")
    inside = re.sub(
        r"(?s)\\.", lambda one: "''" if one[0] == r"\'" else one[0], found[1]
    )
    return f"E'{inside}'", found.end()
