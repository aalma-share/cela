"""Reads the line that the agent wrote, as a shell would, and runs nothing.

The shell of the server never sees that line. What is read here is checked command by
command, and the line that goes there is written again from it, with every word between
quotes. So what a shell would do by itself with a line is here only if it is written
here: pipes, the three ways to put one command after another, and errors thrown away.
"""

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field

from base.errors import RefusedError

NOWHERE, TOGETHER = "2>/dev/null", "2>&1"
_AFTER = (";", "&&", "||")
_ERRORS = {
    re.compile(r"2>\s*/dev/null(?![^\s|&;])"): NOWHERE,
    re.compile(r"2>&1(?![^\s|&;])"): TOGETHER,
}
# What begins something that a shell puts in its place.
_EXPANDS = re.compile(r"\$[A-Za-z0-9_{(@*#?!$'\"-]|`")
_BRACES = re.compile(r"\{[^\s{}]*(?:,|\.\.)[^\s{}]*\}")
# What a shell reads as the names of files. What is between the [ ] goes to the server
# with no quotes, so it is only letters, numbers and what makes a range.
_SIGNS = re.compile(r"[*?]|\[[!^]?(?:\[:[a-z]+:\]|[\w.,-])+\]")


class Word(str):
    """A word that knows which of its characters no quote kept from the shell.

    Attributes:
        bare: where they are in it.
    """

    __slots__ = ("bare",)

    def __new__(cls, text: str, bare: Iterable[int] = ()) -> "Word":
        word = super().__new__(cls, text)
        word.bare = frozenset(bare)
        return word

    def after(self, start: int) -> "Word":
        """Returns what follows a place of it."""
        return Word(self[start:], (x - start for x in self.bare if x >= start))

    def pieces(self) -> Iterator[tuple[str, bool]]:
        """Returns its text by parts, and which the shell reads as names of files."""
        done = 0
        for found in _SIGNS.finditer(self):
            if found.start() in self.bare:
                yield self[done : found.start()], False
                yield found[0], True
                done = found.end()
        yield self[done:], False


@dataclass
class Stage:
    """One command, between two pipes.

    Attributes:
        words: as a shell would give them to it.
        errors: where what it says of an error goes: NOWHERE, TOGETHER, or nothing said.
    """

    words: list[Word] = field(default_factory=list)
    errors: str = ""


@dataclass
class Pipeline:
    """Commands that go one after another by pipes, and when they run.

    Attributes:
        after: how it goes after the one before: always with `;`, if that one went well
            with `&&`, or if it did not with `||`.
    """

    after: str = ";"
    stages: list[Stage] = field(default_factory=lambda: [Stage()])


@dataclass(frozen=True)
class _Operator:
    text: str


def read(args: list[str]) -> list[Pipeline]:
    """Returns what a request asks to run.

    Args:
        args: what follows the connection's name. One alone is a whole line. Several are
            the words of one that the agent's shell has already divided.

    Raises:
        RefusedError: it has something that is not read here.
    """
    if len(args) == 1:
        tokens = list(_tokens(args[0]))
    else:
        operators = {*_AFTER, "|", NOWHERE, TOGETHER}
        tokens = [_Operator(arg) if arg in operators else _loose(arg) for arg in args]
    return _arranged(tokens)


def _loose(arg: str) -> Word:
    """Returns a word whose quotes the agent's shell has already taken off.

    Its signs are read, since they were kept from that shell for this one. A ~ is not,
    but at the beginning of a path, where check.py reads it always.
    """
    return Word(arg, (at for at, char in enumerate(arg) if char != "~"))


def _arranged(tokens: list[Word | _Operator]) -> list[Pipeline]:
    """Returns the words and the operators as the pipelines they make."""
    found = [Pipeline()]
    for token in tokens:
        stage = found[-1].stages[-1]
        if isinstance(token, str):
            stage.words.append(token)
        elif token.text in (NOWHERE, TOGETHER):
            stage.errors = token.text
        elif not stage.words:
            # A line may be left empty between two others.
            if token.text != ";" or len(found[-1].stages) > 1:
                raise RefusedError(f"there is no command before {token.text}")
        elif token.text == "|":
            found[-1].stages.append(Stage())
        else:
            found.append(Pipeline(token.text))
    if not found[-1].stages[-1].words:
        last = found.pop()
        if len(last.stages) > 1 or last.after != ";":
            raise RefusedError("there is no command after the last | && or ||")
    if not found:
        raise RefusedError("no command was given, such as: 'ls -la /var/log'")
    return found


class _Reader:
    """Goes over a line, one character or one quoted text at a time."""

    def __init__(self, line: str) -> None:
        self.line = line.replace("\r\n", "\n")
        self.at = 0

    def rest(self) -> str:
        return self.line[self.at :]

    def single(self) -> str:
        """Returns what is between single quotes, where nothing is special."""
        end = self.line.find("'", self.at + 1)
        if end < 0:
            raise RefusedError("a single quote has no other to close it")
        text, self.at = self.line[self.at + 1 : end], end + 1
        return text

    def double(self) -> str:
        """Returns what is between double quotes."""
        self.at += 1
        text = ""
        while self.at < len(self.line):
            char, after = self.line[self.at], self.line[self.at + 1 : self.at + 2]
            if char == '"':
                self.at += 1
                return text
            if char == "\\" and after and after in '$`"\\\n':
                text += "" if after == "\n" else after
                self.at += 2
                continue
            self._check_expands('"')
            text += char
            self.at += 1
        raise RefusedError("a double quote has no other to close it")

    def escaped(self) -> str:
        """Returns the character after a backslash, outside of quotes."""
        char = self.line[self.at + 1 : self.at + 2]
        self.at += 2
        return char or "\\"

    def plain(self) -> str:
        """Returns one character of a word with no quotes."""
        char = self.line[self.at]
        self._check_expands("")
        if char in "<>()&":
            both = self.line.startswith("&>", self.at)
            raise RefusedError(_WHY_NOT[">" if both else char])
        if found := _BRACES.match(self.line, self.at):
            raise RefusedError(
                f"{found[0]} is not expanded here: write each one, or put it between"
                " quotes if it is part of a text"
            )
        self.at += 1
        return char

    def _check_expands(self, closing: str) -> None:
        found = _EXPANDS.match(self.line, self.at)
        if found and not (closing and found[0] == f"${closing}"):
            raise RefusedError(
                "no variable, nor $(...) or `...`, is read here: write what it would"
                " say, ~ for the home folder, and a $ of a text between single quotes"
            )


_WHY_NOT = {
    "<": "< is not read here: give the file to the command itself",
    ">": "> writes a file, and this connection only reads. What a command brings is the"
    " answer. Only 2>/dev/null and 2>&1 are read",
    "(": "( ) are not read here: in find, write them as \\( and \\)",
    ")": "( ) are not read here: in find, write them as \\( and \\)",
    "&": "& leaves something running, which nothing here does: put a command after"
    " another with && or ;",
}


def _tokens(line: str) -> Iterator[Word | _Operator]:
    """Returns the words and the operators of a line."""
    reader, goes_on = _Reader(line), False
    while rest := reader.rest():
        if found := _BETWEEN.match(rest):
            reader.at += len(found[0])
        elif goes_on and rest[0] == "\n":
            # After a | && or || the command may be in the next line.
            reader.at += 1
        elif operator := _operator(rest, between_words=True):
            length, text = operator
            reader.at += length
            goes_on = text in ("|", "&&", "||")
            yield _Operator(text)
        else:
            goes_on = False
            yield _word(reader)


# Spaces, a line that goes on in the next one, and a comment.
_BETWEEN = re.compile(r"(?:[^\S\n]|\\\n)+|#[^\n]*")


def _word(reader: _Reader) -> Word:
    """Returns the word that is next."""
    take = {"'": reader.single, '"': reader.double, "\\": reader.escaped}
    text, bare = "", []
    while (rest := reader.rest()) and not rest[0].isspace():
        if rest.startswith("\\\n"):
            reader.at += 2
            continue
        if _operator(rest, between_words=False):
            break
        if rest[0] not in take:
            bare.append(len(text))
        text += take.get(rest[0], reader.plain)()
    return Word(text, bare)


def _operator(rest: str, between_words: bool) -> tuple[int, str] | None:
    """Returns the operator that a text begins with, after how long it is, or None."""
    if between_words:
        for pattern, text in _ERRORS.items():
            if found := pattern.match(rest):
                return len(found[0]), text
    if rest[0] == "\n":
        return 1, ";"
    two = rest[:2]
    if two in _AFTER:
        return 2, two
    if two == "|&":
        raise RefusedError("write 2>&1 | in the place of |&")
    return (1, rest[0]) if rest[0] in ";|" else None
