"""Which reads of Azure DevOps a connection may run, and only in its organization.

Nothing is asked of the CLI here: a command it would take otherwise than it is read here
is refused. What is let through still has the login's own permissions as its limit.
"""

import re
from typing import Any
from urllib.parse import unquote

from base.errors import RefusedError
from base.names import secret_file
from systems.azure import arguments
from systems.azure.arguments import decoded, quoted
from systems.devops.commands import (
    ADDRESSES,
    AUDIENCE,
    BRANCHES,
    HOST,
    IMAGES,
    LISTS,
    NO_PAGE,
    PARAMETERS,
    PATHS,
    VALUES,
)

_LOGIN = re.compile(r"[^\s@]+@[^\s@]+")
_ORGANIZATION = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,48}[a-z0-9])?", re.IGNORECASE)
# What may be before _apis: the project, and the team of it.
_MOST_BEFORE = 2
_NUMBER = re.compile(r"[0-9]{1,18}")
_NOT_IN_A_NAME = re.compile(r"[?#\\\x00-\x1f\x7f]")


def check_settings(settings: dict[str, Any]) -> None:
    """Checks a connection's own settings, as its file has them.

    Raises:
        ValueError: what is wrong with them.
    """
    if not _ORGANIZATION.fullmatch(settings["organization"]):
        raise ValueError(
            "organization is its name alone: contoso, of https://dev.azure.com/contoso"
        )
    if not _LOGIN.fullmatch(settings["signs_in_as"]):
        raise ValueError("signs_in_as is an account, such as reader@example.com")


def check(request: dict[str, Any], settings: dict[str, Any]) -> str:
    """Returns the verdict on a request: this type only reads.

    Raises:
        RefusedError: it is not one of the reads, or it is not of this organization.
    """
    command(request, settings)
    return "read"


def command(request: dict[str, Any], settings: dict[str, Any]) -> list[str]:
    """Returns what follows `az`, with the connection's organization, once it passes.

    Raises:
        RefusedError: it does not.
    """
    args, own = request["args"], settings["organization"].lower()
    if not args:
        raise RefusedError(
            "no command was given, such as: boards work-item show --id 1"
        )
    for arg in args:
        arguments.check_text(arg)
    name, given = arguments.given(args, LISTS)
    if name == "rest":
        return [*args, *_check_rest(given, own)]
    if name == IMAGES:
        _check_images(given)
    for option in BRANCHES & set(given):
        if any(mark in value for value in given[option] for mark in "&#"):
            raise RefusedError(
                f"{option} goes into the address as it is, where & and # end it: write"
                " them as %26 and %23"
            )
    return [*args, *_organization(given, own)]


def images_of(args: list[str]) -> str | None:
    """Returns the work item whose images a command that passed asks for, if it does."""
    name, given = arguments.given(args, LISTS)
    return given["--id"][0] if name == IMAGES else None


def _check_images(given: dict[str, list[str]]) -> None:
    one = given.get("--id", [])
    if (
        len(one) != 1
        or not _NUMBER.fullmatch(one[0])
        or given.get("--output", ["json"]) != ["json"]
        or set(given) - {"--id", "--organization", "--output"}
    ):
        raise RefusedError(
            f"{IMAGES} takes --id <the number of one work item>, and nothing else"
        )


def _organization(given: dict[str, list[str]], own: str) -> list[str]:
    """Returns what is added so that the command is of this organization."""
    address = f"https://{HOST}/{own}"
    # Without it, the CLI runs git to look for another one in the folder it is in.
    added = ["--detect", "false"]
    if "--organization" not in given:
        return ["--organization", address, *added]
    if [x.lower().rstrip("/") for x in given["--organization"]] != [address]:
        raise RefusedError(
            "this connection reads its own organization and no other: leave"
            " --organization out, and Cela adds it"
        )
    return added


def _check_rest(given: dict[str, list[str]], own: str) -> list[str]:
    """Checks an `az rest`, and returns what is added to it."""
    address, parameters = arguments.check_rest(given, {AUDIENCE}, {NO_PAGE[0].lower()})
    if address.netloc != HOST:
        raise RefusedError(
            f"az rest would send the owner's token to {quoted(address.netloc)}: here it"
            f" goes only to https://{HOST}/{own}"
        )
    kind = _check_address(address.path, own)
    _check_parameters(kind, [(name.lower(), value) for name, value in parameters])
    header = "=".join(NO_PAGE)
    if any(x.lower() != header.lower() for x in given.get("--headers", [])):
        raise RefusedError(f"the only header here is {header}, which Cela adds")
    added = []
    if "--resource" not in given:
        added += ["--resource", AUDIENCE]
    if not given.get("--headers"):
        added += ["--headers", header]
    return added


def _check_address(written: str, own: str) -> str:
    """Returns what an address reads, once it is of this organization."""
    path = decoded(written).lower()
    parts = path.removeprefix("/").split("/")
    if parts[0] != own:
        raise RefusedError(
            f"the address begins with https://{HOST}/{own}/, this connection's"
            " organization"
        )
    before, apis, after = parts, [], []
    if "_apis" in parts:
        at = parts.index("_apis")
        before, apis, after = parts[1:at], parts[at : at + 1], parts[at + 1 :]
    # What is written as a code could be read as a name, or as what it is, so the
    # address has to be the same both ways.
    if (
        not apis
        or len(before) > _MOST_BEFORE
        or not all(parts)
        or len(parts) != written.count("/")
        or path != unquote(written).lower()
        or _NOT_IN_A_NAME.search(path)
    ):
        raise RefusedError(
            f"an address is https://{HOST}/{own}/<project>/_apis/ and what it reads,"
            " with the project only where it is needed"
        )
    for kind in ADDRESSES:
        if _is_of(after, kind.split("/")):
            return kind
    raise RefusedError(
        f"{quoted('_apis/' + '/'.join(after))} is not one of the addresses that az rest"
        " reads here, since some bring a credential or a file with no name to look at:"
        " if this one does not, the owner can ask for it to be added"
    )


def _is_of(parts: list[str], kind: list[str]) -> bool:
    return len(parts) == len(kind) and all(
        one in ("*", part) for part, one in zip(parts, kind, strict=True)
    )


def _check_parameters(kind: str, parameters: list[tuple[str, str]]) -> None:
    names, given = [name for name, _ in parameters], dict(parameters)
    for name, value in parameters:
        arguments.check_parameter(name, PARAMETERS | set(VALUES))
        if names.count(name) > 1:
            raise RefusedError(f"{name} is given twice, and only one would count")
        if name in VALUES and value.lower() not in VALUES[name]:
            raise RefusedError(f"{name} is one of {', '.join(sorted(VALUES[name]))}")
        if name in PATHS and not decoded(value).isprintable():
            raise RefusedError(f"{name} has a character that does not show")
        if name in PATHS and (secret := secret_file(decoded(value))):
            raise RefusedError(
                f"{quoted(secret)}: a file whose name says that it holds a secret"
                " never goes"
            )
    # Of a folder it would be the content of every file in it, with no name to look at.
    several = {"scopepath", "recursionlevel"} & set(names)
    content = "includecontent" in names or given.get("$format", "").lower() == "text"
    of_a_file = not decoded(given.get("path", "/")).endswith(("/", "\\"))
    if kind.endswith("/items") and content and (several or not of_a_file):
        raise RefusedError(
            "includeContent and $format=text go with the path of one file, and with no"
            " scopePath nor recursionLevel"
        )
