"""What may be asked of a server: each command, with what it takes.

Everything here is a list of what is allowed, and what is missing is refused. It is the
only barrier there is: SSH has no session that only reads.

The commands are in reads.toml, which says how each is written there, and the ones that
were looked at and left out in left-out.toml.
"""

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

_HERE = Path(__file__).parent
_OPERAND = re.compile(r"(\+?[A-Z_]+)(\*\*|\*|\?)?")
# As many as there may be, in the place of any number.
MANY = 10_000


@dataclass(frozen=True)
class Option:
    """One option of a command.

    Attributes:
        name: the first of its names.
        takes: what its value is, or an empty text when it takes none.
        may_go_alone: whether it may go without its value, which then goes joined to it.
    """

    name: str
    takes: str = ""
    may_go_alone: bool = False


@dataclass(frozen=True)
class Operand:
    """What goes without a dash.

    Attributes:
        kind: what it is.
        least: how many there have to be.
        most: how many there may be.
        rest: whether what is left of the line is of it, dashes and all.
    """

    kind: str
    least: int
    most: int
    rest: bool = False


@dataclass
class Takes:
    """What one command takes.

    Attributes:
        options: each one by each of its names.
        needs: the options it only runs with.
        whole: whether its options are words with a single dash, as those of find, so
            that several letters together are never several options.
    """

    operands: list[Operand] = field(default_factory=list)
    options: dict[str, Option] = field(default_factory=dict)
    needs: list[str] = field(default_factory=list)
    whole: bool = False


def _takes(text: str) -> Takes:
    """Reads what reads.toml says of one command."""
    takes = Takes()
    for part in text.split():
        if found := _OPERAND.fullmatch(part):
            kind, many = found.groups()
            least, most = (1, 1) if many is None else (0, 1 if many == "?" else MANY)
            takes.operands.append(Operand(kind, least, most, many == "**"))
            continue
        needed = len(part) > 1 and part.endswith("!")
        spelled, _, value = (part[:-1] if needed else part).partition("=")
        names = spelled.split("/")
        option = Option(names[0], value.removesuffix("?"), value.endswith("?"))
        takes.options |= dict.fromkeys(names, option)
        if needed:
            takes.needs.append(names[0])
        takes.whole |= any(re.fullmatch(r"-[a-z]\w+", name) for name in names)
    return takes


def _read(file: str) -> dict[str, dict[str, str]]:
    return tomllib.loads((_HERE / file).read_text(encoding="utf-8"))


COMMANDS = {
    name: _takes(text)
    for section in _read("reads.toml").values()
    for name, text in section.items()
}
PROGRAMS = {name.split()[0] for name in COMMANDS}
LEFT_OUT = {
    name: why for why, names in _read("left-out.toml").items() for name in names
}
