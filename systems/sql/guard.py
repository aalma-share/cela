"""Whether a statement is one read, and nothing else, whatever the database.

Each type says its words and how it is written. Whatever only reads goes through; what
is refused changes something, returns a password, or cannot be read for sure. It looks
at the text alone: a view or a function can do what its login may. So each type also
opens a session that does not save anything, and a login that only reads is what holds
against the rest.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from itertools import pairwise
from typing import Any

from base.errors import RefusedError
from base.names import AGENTS
from systems.sql.answer import INSTEAD, MOST_ROWS, ROWS
from systems.sql.text import LETTERS, WORD, UnclosedError, blank, one_word

# What could end a line for the database and not here, or hide from who reads it.
_CONTROL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u2028\u2029]")
_LONE_RETURN = re.compile(r"\r(?!\n)")
# A number that runs into a word: `1e0EXEC` is read as 1e0 and then EXEC, while a look
# for words would see `e0EXEC`. Atomic, so that `0x1F` is not read again as `0`. The
# one letter of a length, as in CLOB(1M), hides no word.
_NUMBER_INTO_WORD = re.compile(
    rf"(?<![A-Za-z0-9_#@${LETTERS}])(?>\$*(?:0[xX][0-9A-Fa-f]*|(?:[0-9]+\.?[0-9]*|\.[0-9]+)"
    r"(?:[eE][+-]?[0-9]+)?))(?![KMGkmg](?![\w#@$]))[A-Za-z_#@$]"
)
# What may come before the first word of a read.
_BEFORE = " \t\r\n;("
# Only from where a word begins: tried from each letter of a long one it takes hours.
_DOTTED = re.compile(r"(?<![\w#@$])[\w#@$]+(?:\s*\.\s*[\w#@$]+)+")
# A name that is called, in quotes or not.
_CALLED = re.compile(r"(?<![\w$])([\w$]++)\s*+\(")
_WORD_OR_PARENTHESIS = re.compile(rf"{WORD.pattern}|[()]")
_LETTERS = re.compile(f"[{LETTERS}]")
# What SQL Server takes for other letters, as it said of each of its collations.
_SAME_AS = str.maketrans(
    {"ß": "ss", "æ": "ae", "Æ": "AE", "œ": "oe", "Œ": "OE", "þ": "th", "Þ": "TH"}
    | {"ø": "o", "Ø": "O", "ð": "d", "Ð": "D", "ƒ": "f", "°": ""}
)


def words(text: str) -> frozenset[str]:
    """Returns the words of a text, in capitals."""
    return frozenset(text.upper().split())


@dataclass(frozen=True)
class Names:
    """Names that a read does not have, quoted or not, and what each of them does.

    Attributes:
        why: what follows the name in the refusal.
        these: the names, in capitals.
        starting: the same, for every name that begins like this.
    """

    why: str
    these: frozenset[str] = frozenset()
    starting: tuple[str, ...] = ()

    def has(self, name: str) -> bool:
        return name in self.these or (
            bool(self.starting) and name.startswith(self.starting)
        )


@dataclass(frozen=True)
class Dialect:
    """What is of one database alone: its words, and how its text is read.

    Attributes:
        words: those that begin a statement that changes something, in capitals. A
            column called like one goes in quotes.
        names: the names that are refused.
        quoted: how a name goes in quotes, for what a refusal says: `name`, or `NAME`
            where the database keeps it in capitals.
        brackets: whether `[name]` is a quoted name.
        nested: whether a comment may have another inside.
        letters: whether a name may have an accent without quotes.
        begins: the words that a read begins with.
        joins: the words that join two SELECT in one statement.
        hints: for a word that is also a hint, the words that follow the hint.
        reads: a pattern of what a read may have with one of those words in it. It is
            taken out before they are looked for.
        modules: what each module of the server that a read may call has that only
            reads. The rest of what begins like one of `are_modules` is refused.
        called: functions that are refused by their name only when they are called.
        patterns: what else is refused once comments and texts are out, and why.
        raw: the same, looked for in the text as it was written.
    """

    words: frozenset[str]
    names: tuple[Names, ...]
    quoted: str
    brackets: bool = False
    nested: bool = False
    letters: bool = False
    begins: frozenset[str] = words("SELECT WITH")
    joins: frozenset[str] = words("UNION EXCEPT INTERSECT ALL DISTINCT")
    hints: dict[str, frozenset[str]] = field(default_factory=dict)
    reads: str = ""
    modules: dict[str, frozenset[str]] = field(default_factory=dict)
    are_modules: tuple[str, ...] = ()
    called: frozenset[str] = words("")
    patterns: tuple[tuple[str, str], ...] = ()
    raw: tuple[tuple[str, str], ...] = ()

    def blank(self, sql: str, **more: Any) -> str:
        """Returns a statement without what is not code, as this database reads it."""
        return blank(sql, brackets=self.brackets, nested=self.nested, **more)


@dataclass(frozen=True)
class Asked:
    """What a request asks of a database: one statement, and how many rows of it."""

    sql: str
    rows: int


def asked(request: dict[str, Any]) -> Asked:
    """Returns what a request asks, which is not checked yet.

    Raises:
        RefusedError: it is not one file, with --rows if more or less are wanted, or it
            wants too many.
    """
    args, rows = list(request["args"]), ROWS
    if "--rows" in args:
        at = args.index("--rows")
        given = args[at + 1] if at + 1 < len(args) else ""
        if not re.fullmatch(r"[1-9][0-9]{0,9}", given):
            raise RefusedError("--rows takes how many rows to bring, such as --rows 50")
        rows = int(given)
        if rows > MOST_ROWS:
            raise RefusedError(f"--rows goes up to {MOST_ROWS}: {INSTEAD}")
        del args[at : at + 2]
    if args or not (request["file"] or "").strip():
        # On its way through cmd one with several lines is cut and `%name%` is replaced,
        # and what is left could be another read.
        raise RefusedError(
            "the statement goes in a file, with --file and its path, since Windows may"
            " change what is written after the connection. --rows says how many rows"
            " to bring"
        )
    return Asked(request["file"], rows)


def without_comments(sql: str, dialect: Dialect) -> str:
    """Returns a statement with no comments, to be checked and to run that way.

    A driver of ODBC runs what is in `--(*VENDOR(X),PRODUCT(Y) ... *)--`.

    Raises:
        RefusedError: a comment or a quote does not end.
    """
    try:
        # As none is left, it does not matter where the database would end each one.
        return blank(sql, brackets=dialect.brackets, nested=True, only_comments=True)
    except UnclosedError as exc:
        raise RefusedError(str(exc)) from None


def check(sql: str, dialect: Dialect) -> None:
    """Refuses a statement that is not one read.

    Raises:
        RefusedError: with the reason, and how to write it if there is a way.
    """
    check_text(sql, dialect)
    body, named = dialect.blank(sql), dialect.blank(sql, names=str)
    for pattern, why in dialect.patterns:
        if re.search(pattern, body):
            raise RefusedError(why)
    first = WORD.search(body)
    # A `;` before a WITH is how many write it, and a parenthesis opens a UNION.
    begins = first is not None and not body[: first.start()].strip(_BEFORE)
    if not begins or first.group().upper() not in dialect.begins:
        more = ", or a VALUES" if "VALUES" in dialect.begins else ""
        raise RefusedError(f"only a SELECT goes here, or a WITH that ends in one{more}")
    if found := _NUMBER_INTO_WORD.search(body):
        raise RefusedError(
            f"a number runs into a word at {found.group()!r}: put a space between them"
        )
    _check_words(body, dialect)
    if unknown := [char for char in named if not _is_known(char)]:
        raise RefusedError(
            f"a name has {unknown[0]!r}, which some servers count as nothing, so it"
            " could be another name there"
        )
    _check_names(named, dialect)
    _check_modules(sql, dialect)
    _check_one(body, dialect.joins)


def check_text(sql: str, dialect: Dialect) -> None:
    """Refuses what cannot be read for sure, or what names an agent in a comment.

    Raises:
        RefusedError: it does.
    """
    if _CONTROL.search(sql) or _LONE_RETURN.search(sql):
        raise RefusedError(
            "it has a control character: write it again with only spaces, tabs and"
            " line ends"
        )
    for pattern, why in dialect.raw:
        if re.search(pattern, sql):
            raise RefusedError(why)
    comments: list[str] = []
    try:
        body = dialect.blank(sql, comments=comments)
    except UnclosedError as exc:
        raise RefusedError(str(exc)) from None
    if found := AGENTS.search(" ".join(comments)):
        raise RefusedError(
            f"a comment says {found.group()}, and what runs there names no agent: take"
            " it out"
        )
    outside = _LETTERS.sub("", body) if dialect.letters else body
    if not outside.isascii():
        odd = next(char for char in outside if not char.isascii())
        raise RefusedError(
            f"{odd!r} is outside a text: a name with it goes as {dialect.quoted}"
        )


def _check_words(body: str, dialect: Dialect) -> None:
    left = re.sub(dialect.reads, " ", body) if dialect.reads else body
    words = [word.upper() for word in WORD.findall(left)]
    for word, after in zip(words, [*words[1:], ""], strict=True):
        if word in dialect.words and after not in dialect.hints.get(word, ()):
            raise RefusedError(
                f"{word} is not of a read. If it is a name here, write it as"
                f" {dialect.quoted.replace('name', word.lower()).replace('NAME', word)}"
            )


def _check_names(named: str, dialect: Dialect) -> None:
    for word in WORD.findall(folded(named)):
        for names in dialect.names:
            if names.has(word.upper()):
                raise RefusedError(f"{word} {names.why}")
    called = {found[1].upper() for found in _CALLED.finditer(named)}
    if other := called & dialect.called:
        raise RefusedError(f"{min(other).lower()}() reaches another server")


def _check_modules(sql: str, dialect: Dialect) -> None:
    """Refuses a function of a module of the server, unless it only reads."""
    if not dialect.are_modules:
        return
    for found in _DOTTED.finditer(dialect.blank(sql, names=one_word)):
        parts = [part.strip().upper() for part in found.group().split(".")]
        for module, called in pairwise(parts):
            reads = dialect.modules.get(module, ())
            if module.startswith(dialect.are_modules) and called not in reads:
                raise RefusedError(
                    f"{module}.{called} may write a file, send something or run what it"
                    " is given. If it is a column, give its table an alias"
                )


def _check_one(body: str, joins: frozenset[str]) -> None:
    """Refuses a second statement, which some databases take with no `;` before it."""
    if ";" in body.strip(" \t\r\n;"):
        raise RefusedError("only one statement goes in each request")
    depth, selects, before = 0, 0, ""
    for found in _WORD_OR_PARENTHESIS.finditer(body):
        word = found.group().upper()
        depth += {"(": 1, ")": -1}.get(word, 0)
        if depth < 0:
            break
        if word == "SELECT" and not depth and before not in joins:
            selects += 1
        before = word
    if depth:
        raise RefusedError("its parentheses do not match")
    if selects > 1:
        raise RefusedError("only one statement goes in each request")


def _is_known(char: str) -> bool:
    """Says whether a character is one that Windows writes in Western Europe.

    Of the rest, SQL Server counts thousands as nothing: with one of them in its middle,
    `sql_logins` is still `sql_logins` there, and is not here. The soft hyphen is one.
    Others turn what their own alphabet does not have into a letter that looks like it.
    """
    return char != "\u00ad" and char.encode("cp1252", "ignore") != b""


def folded(text: str) -> str:
    """Returns a text with each letter as its plain one.

    A database that does not tell a wide letter, or one with an accent, from the plain
    one finds `sql_logins` by either.
    """
    apart = unicodedata.normalize("NFKD", text.translate(_SAME_AS))
    return "".join(char for char in apart if not unicodedata.combining(char))
