"""Reads a command of the Azure CLI as the CLI would, and refuses what it would not.

Each type that is reached through the CLI has its own lists, in its own folder. What is
read of them here, and of a command, is the same for all.
"""

import re
import tomllib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import SplitResult, parse_qsl, unquote, urlsplit

from base.errors import RefusedError

# How many times over a character may be written with its %-code.
_TIMES = 20
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_COMMAND = re.compile(r"[a-z0-9][a-z0-9_-]*")
_DOTS = re.compile(r"(?:^|[/\\=])\.{1,2}(?:[/\\?#]|$)")
_HOST = re.compile(
    r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+"
)
_ONLY = "--query="
# Given twice, each one counts.
ADD_UP = ("--filters", "--order-by")

# What every command takes besides.
EVERYWHERE = "--query -o/--output --only-show-errors"


@dataclass(frozen=True)
class Lists:
    """The commands that a type may run, and those that were looked at and left out.

    Attributes:
        reads: what the page shows of what a connection reads, and the commands of each
            line, with their options.
        commands: the one name each option goes by here, by every name it has, of each
            command.
        only_with: the one --query that a command runs with, where it prints a secret,
            or may, without it. It runs inside the CLI. Spaces do not count.
        left_out: why one that is named as a read was left out, by the command.
    """

    reads: dict[str, dict[str, str]]
    commands: dict[str, dict[str, str]]
    only_with: dict[str, str]
    left_out: dict[str, str]


def read_lists(folder: Path, added: Callable[[str], str]) -> Lists:
    """Reads a type's `reads.toml` and `left-out.toml`.

    Args:
        folder: the type's.
        added: says, of a command, the options that it takes besides those written.
    """
    reads = _read(folder / "reads.toml")
    each = {name: options for line in reads.values() for name, options in line.items()}
    return Lists(
        reads,
        {
            name: _by_name(f"{options} {EVERYWHERE} {added(name)}")
            for name, options in each.items()
        },
        {
            name: option.removeprefix(_ONLY)
            for name, options in each.items()
            for option in options.split()
            if option.startswith(_ONLY)
        },
        {
            name: why
            for why, names in _read(folder / "left-out.toml").items()
            for name in names
        },
    )


def _read(path: Path) -> dict:
    return tomllib.loads(path.read_text(encoding="utf-8"))


def _by_name(options: str) -> dict[str, str]:
    return {
        name: together.rpartition("/")[2]
        for together in options.split()
        if not together.startswith(_ONLY)
        for name in together.split("/")
    }


def check_text(arg: str) -> None:
    """Checks what no argument may have, whatever it is for."""
    if _CONTROL.search(arg):
        raise RefusedError("an argument has a control character, such as a line break")
    # The CLI reads the file that an @ names, also after the first = of an argument.
    value = arg.partition("=")[2] if arg.startswith("-") else arg
    if value.startswith("@") or value.partition("=")[2].startswith("@"):
        raise RefusedError(
            f"{quoted(arg)}: after an @ the Azure CLI reads a file of this machine. In"
            " a text that only has one, such as =@Me, put a space before it"
        )
    if _DOTS.search(decoded(arg)):
        raise RefusedError(f"{quoted(arg)}: no path may go up, with . or ..")


def decoded(text: str) -> str:
    """Returns a text with every %-code read, however many times it was written.

    Raises:
        RefusedError: it was written over and over, which would take minutes to read.
    """
    for _ in range(_TIMES):
        if (read := unquote(text)) == text:
            return text
        text = read
    raise RefusedError(f"it has a % written more than {_TIMES} times over")


def quoted(text: str) -> str:
    """Returns a text as a refusal says it."""
    return repr(text if len(text) <= 120 else f"{text[:120]}…")


def split(args: list[str]) -> tuple[str, list[tuple[str, list[str]]]]:
    """Splits the command, which is all that comes before the first option, from them.

    What follows an option is its value: something called `delete-me` is a name.
    """
    words: list[str] = []
    options: list[tuple[str, list[str]]] = []
    for arg in args:
        if arg.startswith("-"):
            name, equals, value = arg.partition("=")
            options.append((name, [value] if equals else []))
        elif options:
            options[-1][1].append(arg)
        else:
            words.append(arg)
    # Two words in one argument are not two for the CLI.
    plain = all(_COMMAND.fullmatch(word) for word in words)
    return " ".join(words) if plain else "", options


def given(args: list[str], lists: Lists) -> tuple[str, dict[str, list[str]]]:
    """Returns the command, and the values of each option by the one name it has here.

    Raises:
        RefusedError: it is not on the list, or not with those options.
    """
    name, options = split(args)
    known = lists.commands.get(name)
    if known is None:
        raise RefusedError(_not_known(name, lists))
    found: dict[str, list[str]] = {}
    for option, values in options:
        one = known.get(option)
        if one is None:
            takes = ", ".join(sorted(set(known.values())))
            raise RefusedError(
                f"az {name} does not take {quoted(option)} here. Written in full, it"
                f" takes {takes}"
            )
        if one in found and one not in ADD_UP:
            raise RefusedError(f"{option} is given twice, and only one would count")
        found[one] = [*found.get(one, []), *values]
    only = lists.only_with.get(name)
    if only and [x.replace(" ", "") for x in found.get("--query", [])] != [only]:
        raise RefusedError(
            f"az {name} would print a secret, or a part of one, so it runs only with"
            f' --query "{only}"'
        )
    return name, found


def _not_known(name: str, lists: Lists) -> str:
    if name.startswith("az "):
        return "leave az out: what follows the connection is the command itself"
    if name in lists.left_out:
        return (
            f"az {name} was looked at and left out of the reads: {lists.left_out[name]}"
        )
    said = f"az {quoted(name)}" if name else "that"
    return (
        f"{said} is not one of the reads that Cela knows: if it only reads, and returns"
        " no secret, the owner can ask for it to be added"
    )


def check_rest(
    options: dict[str, list[str]], audiences: set[str], headers: set[str]
) -> tuple[SplitResult, list[tuple[str, str]]]:
    """Checks what an `az rest` of any type has to be.

    Returns:
        The address, with the host in small letters, and its parameters: those written
        in it and those given apart.

    Raises:
        RefusedError: it is not a GET of one plain address.
    """
    if [x.upper() for x in options.get("--method", [])] != ["GET"]:
        raise RefusedError("az rest runs only with --method GET, written")
    if len(options.get("--url", [])) != 1:
        raise RefusedError("az rest needs one --url")
    address = _address(options["--url"][0])
    if "--resource" in options:
        audience = [x.lower().rstrip("/") for x in options["--resource"]]
        if len(audience) != 1 or audience[0] not in audiences:
            raise RefusedError(f"--resource is one of {', '.join(sorted(audiences))}")
    parameters = parse_qsl(address.query, keep_blank_values=True)
    for pair in options.get("--uri-parameters", []):
        # The CLI first tries it as JSON and as a Python literal, where others can hide.
        # One of the names on the list and an = begin neither.
        name, equals, value = pair.partition("=")
        if not equals:
            raise RefusedError(f"a parameter is name=value, and not {quoted(pair)}")
        parameters.append((name, value))
    for header in options.get("--headers", []):
        name, equals, _ = header.partition("=")
        if not equals or name.lower() not in headers:
            raise RefusedError(
                f"az rest sends only these headers, as name=value:"
                f" {', '.join(sorted(headers))}"
            )
    return address, parameters


def _address(url: str) -> SplitResult:
    if not url.isascii() or " " in url or "\\" in url:
        raise RefusedError("the address has a space, a \\ or what is not ASCII")
    if not url.lower().startswith("https://"):
        raise RefusedError("the address begins with https://")
    try:
        parts = urlsplit(url)
    except ValueError:
        raise RefusedError("the address cannot be read") from None
    host = parts.netloc.lower()
    # With a user, a port or a code in it, the CLI could read another host than this.
    if not _HOST.fullmatch(host):
        raise RefusedError(f"{quoted(host)} is not a host's plain name")
    return parts._replace(netloc=host)


def check_parameter(name: str, taken: set[str]) -> None:
    """Checks a parameter by its name: its value can be a query, of any words."""
    if name.lower() not in taken:
        raise RefusedError(
            f"{quoted(name)} is not one of the parameters that az rest takes here,"
            f" since some add a credential to an answer: {', '.join(sorted(taken))}"
        )
