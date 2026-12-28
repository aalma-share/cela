"""Which commands a connection may run on its server: only those that read.

Nothing goes to the server here. A command that its own program would take otherwise
than it is read here is refused, and what passes is written again from what was read.
"""

import difflib
import re
import shlex
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from pathlib import PurePosixPath, PureWindowsPath
from typing import Any

from base.errors import RefusedError
from systems.linux import line, secret_names
from systems.linux.commands import (
    COMMANDS,
    LEFT_OUT,
    PROGRAMS,
    Operand,
    Option,
    Takes,
)
from systems.linux.line import Word

_SERVER = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?(?::[0-9]{1,5})?")
_USER = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.@\\-]*")
# ssh puts something in the place of these in the path of a key.
_NOT_IN_A_KEY = re.compile(r"[%$\"\x00-\x1f]")
# Other bytes than these would be another command to whoever reads the activity.
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
# What the agent's shell leaves as it is only between quotes.
_SIGNS = re.compile(r"[|;&$]")
# What a path may have and is shown with no quotes.
_PLAIN = re.compile(r"[\w@%+=:,./~*?-]+")
# What a program takes after the option as another word, when it looks like this.
_AS_ANOTHER_WORD = {
    ("lsof", "-i"): re.compile(r"[^-].*"),
    ("journalctl", "-b"): re.compile(r"[+-]?[0-9]+"),
    ("journalctl", "-n"): re.compile(r"\+?[0-9]+|all"),
    ("sar", "-u"): re.compile(r"ALL"),
}
# Whose options go joined to their value with an =.
_JOINED = {"nslookup"}
# When ps does not understand its line, it reads it again by other rules, in which an e
# shows the environment of each process. So it is given none: -A is the same as -e, and
# a value with a long name is read in one way only.
_OF_PS = {
    **{"-e": "-A", "-u": "--user", "-U": "--User", "-G": "--Group"},
    "-s": "--sid",
    **{"-p": "--pid", "-t": "--tty", "-o": "--format"},
}
# Whose options go always apart from it.
_APART = {"sar"}
# These read what they are given in their own way, in which a value that begins with a
# dash could be one more option. The rest do it as every program of GNU.
_OWN_WAY = {
    *("awk", "dig", "fuser", "host", "iostat", "jq", "lsof", "mpstat", "nslookup"),
    *("pidstat", "ps", "sar", "top", "tree", "unzip"),
    *("airflow dags overview", "airflow dags why", "airflow tasks log"),
}
_SHOWN = 12


@dataclass(frozen=True)
class Path:
    """A file or a folder that a command is given.

    Attributes:
        text: as the agent wrote it.
        is_read: whether what it holds is read, and not only looked at from outside.
        as_it_is: whether it goes with no ./ before it, because the command says it, or
            compares it with something.
    """

    text: Word
    is_read: bool = False
    as_it_is: bool = False


@dataclass
class Command:
    """One command that passed.

    Attributes:
        name: the one in reads.toml.
        options: what goes after its name.
        operands: what goes at the end.
        errors: as in line.Stage.
        added: what Cela puts between them, so that it only reads.
        searches: whether it reads all that there is in a folder.
    """

    name: str
    options: list[str | Path] = field(default_factory=list)
    operands: list[str | Path] = field(default_factory=list)
    errors: str = ""
    added: list[str] = field(default_factory=list)
    searches: bool = False

    @property
    def words(self) -> list[str | Path]:
        """What the agent gave it."""
        return [*self.options, *self.operands]

    def paths(self) -> list[Path]:
        """Returns the files whose content it reads."""
        paths = [x for x in self.words if isinstance(x, Path) and x.is_read]
        # With none, it searches where it is.
        return paths or ([Path(Word("."), True)] if self.searches else [])


@dataclass
class Pipeline:
    """The commands that go one after another by pipes. `after` is as in line.py."""

    after: str
    commands: list[Command]


def check_settings(settings: dict[str, Any]) -> None:
    """Checks a connection's own settings, as its file has them.

    Raises:
        ValueError: what is wrong with them.
    """
    if not _SERVER.fullmatch(settings["server"]):
        raise ValueError(
            "server is a name or an address, such as server.example.com, with its port"
            " if it is not 22, as in server.example.com:2222"
        )
    if not _USER.fullmatch(settings["user"]):
        raise ValueError("user is the name of an account, such as reader")
    key = settings["key"]
    whole = PureWindowsPath(key).is_absolute() or PurePosixPath(key).is_absolute()
    if not whole:
        raise ValueError(
            r"key is the whole path of a file, such as C:\Users\owner\keys\server.key"
        )
    if key.lower().endswith(".pub"):
        raise ValueError("key is the private one, and not the .pub beside it")
    if _NOT_IN_A_KEY.search(key):
        raise ValueError(
            'key has a % or a $ or a ", which ssh takes for something else'
        )


def check(request: dict[str, Any], settings: dict[str, Any]) -> str:
    """Returns the verdict on a request: this type only reads.

    Raises:
        RefusedError: it has something that is not one of the reads.
    """
    del settings
    pipelines(request)
    return "read"


def pipelines(request: dict[str, Any]) -> list[Pipeline]:
    """Returns what a request asks to run, once all of it passes.

    Raises:
        RefusedError: it does not.
    """
    args = request["args"]
    try:
        return [
            Pipeline(asked.after, [_command(stage) for stage in asked.stages])
            for asked in line.read(args)
        ]
    except RefusedError as exc:
        if len(args) > 1 and any(_SIGNS.search(arg) for arg in args):
            raise RefusedError(
                f"{exc}. A line with signs such as | or $ in its words goes whole,"
                " between one pair of quotes"
            ) from None
        raise


def shown(asked: list[Pipeline]) -> str:
    """Returns what runs on one line, for the activity."""
    said = ""
    for pipeline in asked:
        commands = []
        for command in pipeline.commands:
            words = [x.text if isinstance(x, Path) else x for x in command.words]
            quoted = [x if _PLAIN.fullmatch(x) else shlex.quote(x) for x in words]
            errors = [command.errors] if command.errors else []
            commands.append(" ".join([command.name, *quoted, *errors]))
        before = f"{' ' * (pipeline.after != ';')}{pipeline.after} " if said else ""
        said += before + " | ".join(commands)
    return said


def _command(stage: line.Stage) -> Command:
    """Returns one command, once it passes."""
    for word in stage.words:
        if _CONTROL.search(word):
            raise RefusedError("the command has a character that is not of a text")
    name = _name(stage.words)
    given = _Given(name, COMMANDS[name], stage.words[len(name.split()) :])
    command = Command(name, *given.read(), stage.errors)
    if name in _GREPS and "-r" in given.options:
        command.searches = True
        # After those of the agent, since the last one that fits a file wins.
        command.added = secret_names.for_grep()
    if name == "sed":
        command.added = ["--sandbox"]
    if name.startswith("apt"):
        # As root it would write again what it keeps of the packages.
        caches = ("pkgcache", "srcpkgcache")
        command.added = [f"--option=Dir::Cache::{cache}=" for cache in caches]
    if name == "uniq" and any(_has_signs(x.text) for x in command.paths()):
        raise RefusedError(
            "uniq writes in the second file that it is given, and a * may bring two:"
            " give it one by its whole name, or write cat before it, with a |"
        )
    return command


_GREPS = {"grep", "egrep", "fgrep"}
# The options of find that go before where it looks.
_LINKS = {"-H", "-L", "-P"}


def _name(words: list[str]) -> str:
    """Returns the name in reads.toml that a command begins with."""
    starts = [" ".join(words[:count]) for count in (3, 2, 1) if count <= len(words)]
    # The longest one, so that `airflow dags why` is not taken for another of its group.
    for start in starts:
        if start in COMMANDS:
            return start
        if start in LEFT_OUT:
            raise RefusedError(f"{start} does not run here: {LEFT_OUT[start]}")
    program = words[0]
    if re.fullmatch(r"\w+=.*", program, re.DOTALL):
        raise RefusedError("no variable is set here: write the command alone")
    if "/" in program:
        raise RefusedError(
            f"{program} is not run by its path, since nobody has reviewed what is"
            " there: a command goes by its name alone, such as grep"
        )
    if program in PROGRAMS:
        own = sorted(name for name in COMMANDS if name.split()[0] == program)
        raise RefusedError(
            f"{' '.join(words[:3])} is not one of the reads of {program}, which begin"
            f" with: {', '.join(own)}"
        )
    if " " in program:
        raise RefusedError(
            "the whole line goes between one pair of quotes, or none of it does"
        )
    close = difflib.get_close_matches(program, PROGRAMS, n=3)
    raise RefusedError(
        f"{program} is not one of the commands that were reviewed"
        + (f". These look like it: {', '.join(close)}" if close else "")
    )


class _Given:
    """Reads what follows a command's name, as its program would."""

    def __init__(self, name: str, takes: Takes, words: list[Word]) -> None:
        self.name = name
        self.takes = takes
        self.left = list(words)
        # The options, by the first of their names.
        self.options: set[str] = set()
        self.operands: list[Word] = []
        self._found: list[str | Path] = []

    def read(self) -> tuple[list[str | Path], list[str | Path]]:
        """Returns its options and the rest of its words, as they go to the server.

        Raises:
            RefusedError: there is one that it may not have, or one is missing.
        """
        ended = False
        while self.left:
            if not self.operands and self._takes_the_rest():
                return [], [_of_echo(word) for word in self.left]
            word = self.left.pop(0)
            if word == "--" and not self.takes.whole and not ended:
                ended = True
            elif ended or not self._is_option(word):
                self._operand(word)
            else:
                self._option(word)
        if missing := [x for x in self.takes.needs if x not in self.options]:
            needed = " and ".join(missing)
            raise RefusedError(f"{self.name} runs here only with {needed}")
        found = self._of_the_operands()
        if self.name == "find":
            # Its own order: how links are taken, where, and what to look for.
            links = [x for x in self._found if x in _LINKS]
            tests = [x for x in self._found if x not in _LINKS]
            return [], [*links, *found, *tests]
        # With it, none of them can be taken for an option.
        return self._found, [*(["--"] if ended else []), *found]

    def _takes_the_rest(self) -> bool:
        return any(operand.rest for operand in self.takes.operands)

    def _is_option(self, word: str) -> bool:
        if word in self.takes.options:
            return True
        return len(word) > 1 and word.startswith("-")

    def _option(self, word: Word) -> None:
        """Reads an option, or several with a single dash, and takes their values."""
        options = self.takes.options
        name, equals, _ = word.partition("=")
        value = word.after(len(name) + 1)
        if word in options:
            self._take(word, None)
        elif re.fullmatch(r"-[0-9]+", word) and "-NUMBER" in options:
            self._add("-NUMBER", word)
        elif name in options and equals and (self.takes.whole or name[:2] == "--"):
            self._take(name, value)
        elif self.takes.whole or word.startswith("--"):
            raise self._unknown(name)
        else:
            self._together(word)

    def _together(self, word: Word) -> None:
        """Reads letters that go together, such as -la or -n50."""
        for at, letter in enumerate(word[1:], start=2):
            option = self.takes.options.get(f"-{letter}")
            if option is None:
                raise self._unknown(f"-{letter}", word)
            if option.takes and word[at:]:
                self._take(f"-{letter}", word.after(at))
                return
            self._take(f"-{letter}", None)

    def _take(self, name: str, value: Word | None) -> None:
        """Adds an option, with the value that goes joined to it or the next word."""
        option = self.takes.options[name]
        if not option.takes:
            if value is not None:
                raise RefusedError(f"{self.name}: {name} takes no value")
            self._add(name)
            return
        if value is None and option.may_go_alone:
            looks = _AS_ANOTHER_WORD.get((self.name, option.name))
            if not (looks and self.left and looks.fullmatch(self.left[0])):
                self._add(name)
                return
        if value is None:
            if not self.left:
                raise RefusedError(f"{self.name}: {name} needs a value after it")
            value = self.left.pop(0)
        self._add(name, value, option)

    def _add(
        self, name: str, value: Word | str = "", option: Option | None = None
    ) -> None:
        own = self.takes.options[name].name
        self.options.add(own)
        name = _OF_PS.get(name, name) if self.name == "ps" else name
        if option is None:
            self._found.append(value or name)
            return
        checked = self._checked(option.takes, value)
        dashed = value.startswith("-") and len(value) > 1 and checked == value
        long = name.startswith("--")
        if dashed and self.name in _OWN_WAY and not (self.name == "ps" and long):
            raise RefusedError(
                f"{self.name}: {name} needs a value after it, and {value} may be taken"
                " for one more option"
            )
        # Joined to it, a value is never one more option. In find it never is.
        joined = option.may_go_alone or (dashed and self.name != "find")
        if self.name in _JOINED or (joined and self.name not in _APART):
            # It is not a path in any of them.
            equals = "=" if long or self.takes.whole else ""
            self._found.append(f"{name}{equals}{value}")
        else:
            self._found += [name, checked]

    def _unknown(self, name: str, word: str = "") -> RefusedError:
        why = LEFT_OUT.get(f"{self.name} {name}")
        if why:
            return RefusedError(f"{self.name} {name} does not run here: {why}")
        of = f", of {word}," if word and word != name else ""
        own = list(dict.fromkeys(x.name for x in self.takes.options.values()))
        shown = " ".join(own[:_SHOWN]) + (" ..." if len(own) > _SHOWN else "")
        return RefusedError(
            f"{self.name} does not take {name}{of} here"
            + (f": it takes {shown}. The page shows them all" if own else "")
        )

    def _operand(self, word: Word) -> None:
        if self.name == "find":
            if not _LINKS.issuperset(self._found):
                raise RefusedError(
                    f"find: {word} goes before the options, or lacks one before it"
                )
            if 0 in word.bare and word[:1] in ("*", "?", "["):
                raise RefusedError(
                    f"find: write ./{word} or the whole path, so that no file of there"
                    " is taken for an option"
                )
        if word.startswith("-") and len(word) > 1 and self.name in _OWN_WAY:
            raise RefusedError(f"{self.name} does not take {word} here")
        self.operands.append(word)

    def _of_the_operands(self) -> list[str | Path]:
        """Returns what goes without a dash, once each one is of its kind."""
        # A pattern that was given with its own option is not one of these.
        given = {self.takes.options[x].takes for x in self.options} & {"PATTERN", "SED"}
        kinds = [x for x in self.takes.operands if x.kind not in given]
        return [self._checked(kind, word) for kind, word in self._in_kinds(kinds)]

    def _in_kinds(self, kinds: list[Operand]) -> Iterator[tuple[str, Word]]:
        left = list(self.operands)
        for kind in kinds:
            if len(left) < kind.least:
                raise RefusedError(f"{self.name} needs its {kind.kind}")
            taken, left = left[: kind.most], left[kind.most :]
            yield from ((kind.kind, word) for word in taken)
        if left:
            raise RefusedError(f"{self.name} does not take {left[0]} here")

    def _checked(self, kind: str, word: Word) -> str | Path:
        """Returns a value as it goes to the server, once it is of its kind."""
        if kind in ("FILE", "PATH"):
            path = _path(word, kind == "FILE")
            # It says each file as it was given, and -path looks for it like that.
            bare = self.name == "find" and re.match(r"[\w.]", word)
            return replace(path, as_it_is=True) if bare else path
        if check := _CHECKS.get(kind):
            check(word)
        if kind == "GLOB" and re.match(r"~(/|$)", word):
            # No file has that name, so it is the home folder between quotes too.
            return Word(word, word.bare | {0})
        return _of_echo(word) if kind == "TEXT" and self.name in _SAYS_IT else word


# What only says what it is given, in which a * is the names of files.
_SAYS_IT = {"basename", "dirname"}


def _of_echo(word: Word) -> str | Path:
    """Returns a word of what is said, as a path if the shell there has to read it."""
    return Path(word, as_it_is=True) if _has_signs(word) else word


def _has_signs(word: Word) -> bool:
    return any(is_sign for _, is_sign in word.pieces())


def _path(word: Word, is_read: bool) -> Path | str:
    if word == "-":
        # What comes by the pipe.
        return word
    if any(found.start() in word.bare for found in _VARIABLE.finditer(word)):
        raise RefusedError(
            f"{word} has a $: write the whole path, with ~ for the home folder"
        )
    left = [x for x, is_sign in word.pieces() if not is_sign]
    if any(re.search(r"\[.*\]", x) for x in left) and "[" in _bare(word):
        raise RefusedError(
            f"{word}: between the [ ] of a path go only letters, numbers and ranges,"
            " such as [a-c]. If they are part of its name, put it between quotes"
        )
    if re.match(r"~[^/]", word):
        raise RefusedError(
            f"{word}: of the home folders, only ~/ is read. Write it whole"
        )
    if is_read and (part := secret_names.secret_part(word)):
        raise RefusedError(secret(word, part))
    return Path(word, is_read)


_VARIABLE = re.compile(r"\$[A-Za-z0-9_{(]")


def _bare(word: Word) -> str:
    return "".join(char for at, char in enumerate(word) if at in word.bare)


def secret(path: str, part: str) -> str:
    """Returns why a file is not read."""
    of = "" if path == part else f", by the name of {part}"
    return (
        f"{path} may hold a secret{of}, so it is not read. ls -l says that it is there"
    )


# In awk, what runs a command, what writes a file and what reads one that it was not
# given. A > that compares can be written the other way round.
_AWK = re.compile(r"system|getline|ENVIRON|ARGV|SYMTAB|@|\||>(?!=)")
# In jq, what reads a file that it was not given, and not a field, as in .import or
# {import: 1}.
_JQ = re.compile(r"(?<![.$\w])(?:(?:import|include)(?![\w:])|modulemeta\b)")
# A text in jq. With a comment, or with a part that is a program, where it ends may not
# be where it seems.
_JQ_TEXT = re.compile(r'"(?:[^"\\]|\\.)*"', re.DOTALL)


def _check_awk(program: str) -> None:
    if found := _AWK.search(program.replace("||", "  ")):
        instead = {
            ">": " To compare, write it the other way round, as in 5 < $3. To look for"
            " one in the text, use grep before",
            "|": " Between two columns, give it as in awk -v OFS='|' '{print $1, $2}'."
            " In a pattern, use two, as in /a/ || /b/, or grep -E before",
        }
        raise RefusedError(
            f"awk with {found[0]} may run a command, write a file or read another, so"
            f" it does not run here.{instead.get(found[0], '')}"
        )


def _check_letters(letters: str) -> None:
    # Those that take no value, and not e, which adds the environment of each process.
    if not re.fullmatch(r"[afghjlmnrsuvwxTX]+", letters):
        raise RefusedError(
            f"ps {letters}: without a dash it takes letters such as aux or axjf, and"
            " not e, which shows what each process was given in its environment"
        )


def _check_columns(columns: str) -> None:
    if "env" in columns.lower():
        raise RefusedError(
            "ps does not show the environment of a process here: it has passwords"
        )


def _check_format(text: str) -> None:
    if not text.startswith("+"):
        raise RefusedError(
            f"date {text} would set the clock: a format begins with +, as in +%F, and a"
            " date goes after -d"
        )


def _check_filter(text: str) -> None:
    code = text if "#" in text or "\\(" in text else _JQ_TEXT.sub('""', text)
    if found := _JQ.search(code):
        word = found[0]
        raise RefusedError(
            f"jq with {word} may read a file that was not given, so it does not run"
            f" here. The field of that name goes as .{word}"
        )


def _check_number(number: str) -> None:
    if not re.fullmatch(r"[+-]?[0-9][0-9A-Za-z.]*", number):
        raise RefusedError(f"{number} is not a number")


def _check_radix(radix: str) -> None:
    # strings takes a word with an @ before it as a file with more options.
    if not re.fullmatch(r"[doxn]", radix):
        raise RefusedError(f"{radix} is not one of d, o, x and n")


def _check_lines(lines: str) -> None:
    if not re.fullmatch(r"\+?[0-9]+|all", lines):
        raise RefusedError(f"{lines} is not how many lines, which is a number or all")


def _check_clock(time: str) -> None:
    if not re.fullmatch(r"[0-9]{1,2}:[0-9]{2}(:[0-9]{2})?", time):
        raise RefusedError(f"{time} is not a time of the day, such as 08:30:00")


def _check_port(port: str) -> None:
    if not re.fullmatch(r"[0-9]{1,5}", port):
        raise RefusedError(f"{port} is not a port, which is one number")


_CHECKS = {
    "AWK": _check_awk,
    "FILTER": _check_filter,
    "PORT": _check_port,
    "NUMBER": _check_number,
    "LINES": _check_lines,
    "RADIX": _check_radix,
    "CLOCK": _check_clock,
    "LETTERS": _check_letters,
    "COLUMNS": _check_columns,
    "+FORMAT": _check_format,
}
