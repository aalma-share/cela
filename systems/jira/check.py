"""What a connection of Jira may ask: a search, or an address that only reads."""

import re
import urllib.parse
from dataclasses import dataclass
from typing import Any

from base.errors import RefusedError
from systems.jira.addresses import INTERFACES, LEFT_OUT, PARAMETERS_LEFT_OUT

ROWS = 50
# What Jira itself brings at most, unless who runs it says more.
MOST_ROWS = 1000
FIELDS = ("status", "issuetype", "priority", "assignee", "updated", "summary")

# A DNS name or an address, a port if there is one, and the folder where Jira is.
_ADDRESS = re.compile(
    r"https://([A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?(?::[0-9]{1,5})?"
    r"(?:/[A-Za-z0-9._~-]+)*)/?"
)
_FIELD = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,100}")
_PARAMETER = re.compile(r"[A-Za-z][A-Za-z0-9._-]{0,100}")
# What could end a part of an address, or be read there as something else.
_ODD = re.compile(r"[\x00-\x1f\x7f\\%;?#]|^ | $")


@dataclass(frozen=True)
class Asked:
    """What a request asks, once it passes.

    Attributes:
        path: what follows the address of Jira, as it goes.
        query: the parameters, as they were given.
        fields: in a search by its JQL, the columns of its answer.
    """

    path: str
    query: list[tuple[str, str]]
    fields: tuple[str, ...] = ()


def check_settings(settings: dict[str, Any]) -> None:
    """Checks a connection's own settings, as its file has them.

    Raises:
        ValueError: what is wrong with them.
    """
    found = _ADDRESS.fullmatch(settings["address"])
    host, *folders = found[1].lower().split("/") if found else [""]
    if f".{host.partition(':')[0]}".endswith(".atlassian.net"):
        raise ValueError(
            "address is of a Jira at atlassian.net, which signs in another way and is"
            " not read yet"
        )
    if not found or {"browse", ".", ".."} & set(folders):
        raise ValueError(
            "address is what comes before /browse/ in the address of a ticket, such as"
            " https://jira.example.com/jira, always with https"
        )


def login(settings: dict[str, Any]) -> tuple[str, str]:
    """Returns whose token it needs: the owner's, on that Jira."""
    found = _ADDRESS.fullmatch(settings["address"])
    return f"jira/{found[1]}", found[1]


def check(request: dict[str, Any], settings: dict[str, Any]) -> str:
    """Returns the verdict on a request: this type only reads.

    Raises:
        RefusedError: it asks for something else.
    """
    del settings
    read(request)
    return "read"


def read(request: dict[str, Any]) -> Asked:
    """Returns the read that a request asks for, once it passes.

    Raises:
        RefusedError: it does not.
    """
    args = request["args"]
    if not args or not args[0].strip():
        raise RefusedError("it takes a JQL in quotes, or an address that begins with /")
    if not args[0].startswith("/"):
        return _search(args[0], args[1:])
    if len(args) > 1:
        raise RefusedError(
            "an address goes alone, in quotes, with its parameters after a ?: --rows,"
            " --start and --fields are for a JQL"
        )
    path, _, query = args[0].partition("?")
    parts = _parts(path)
    return Asked("/" + "/".join(parts), _parameters(query))


def _search(jql: str, options: list[str]) -> Asked:
    given = {"--rows": str(ROWS), "--start": "0", "--fields": ",".join(FIELDS)}
    if len(options) % 2 or not set(options[::2]) <= set(given):
        raise RefusedError(
            "a JQL goes in quotes, whole, and after it only --rows, --start and"
            " --fields, each with its value"
        )
    given |= dict(zip(options[::2], options[1::2], strict=True))
    if not re.fullmatch(r"[1-9][0-9]{0,3}", given["--rows"]) or (
        int(given["--rows"]) > MOST_ROWS
    ):
        raise RefusedError(f"--rows takes how many tickets, from 1 to {MOST_ROWS}")
    if not re.fullmatch(r"[0-9]{1,9}", given["--start"]):
        raise RefusedError("--start takes after how many tickets to begin")
    fields = tuple(given["--fields"].split(","))
    if not all(_FIELD.fullmatch(field) for field in fields):
        raise RefusedError(
            "--fields takes the ids of the fields, with commas and no space, such as"
            " summary,customfield_10010: /rest/api/2/field says the ones there are"
        )
    query = [
        ("jql", jql),
        ("startAt", given["--start"]),
        ("maxResults", given["--rows"]),
        ("fields", ",".join(fields)),
    ]
    return Asked("/rest/api/2/search", query, fields)


def _parts(path: str) -> list[str]:
    """Returns the parts of an address, each one as it goes.

    Raises:
        RefusedError: it is not one that only reads.
    """
    parts = path[1:].split("/")
    if any(not part or not part.strip(".") or _ODD.search(part) for part in parts):
        raise RefusedError(
            "that is not an address that may be read: after each / goes a name or an"
            " id, with its spaces as they are, no % and no .."
        )
    small = [part.lower() for part in parts]
    interface = next(
        (one for one in INTERFACES if small[: len(one)] == list(one)), None
    )
    if interface is None:
        names = ", ".join("/" + "/".join(one) for one in INTERFACES)
        raise RefusedError(f"only these interfaces of Jira are read here: {names}")
    # Jira takes the same address with an ending, such as `.json`.
    below = "/".join(small[len(interface) :]).partition(".")[0]
    if why := LEFT_OUT.get(below):
        raise RefusedError(f"/{below} {why}")
    return [urllib.parse.quote(part, safe="") for part in parts]


def _parameters(query: str) -> list[tuple[str, str]]:
    """Returns the parameters of an address, as what each one says.

    Raises:
        RefusedError: one of them does more than choose what is read.
    """
    found = urllib.parse.parse_qsl(query, keep_blank_values=True)
    for name, _ in found:
        if not _PARAMETER.fullmatch(name):
            raise RefusedError(f"{name[:80]!r} is not the name of a parameter")
        if why := PARAMETERS_LEFT_OUT.get(name.lower()):
            raise RefusedError(f"{name} {why}")
    return found
