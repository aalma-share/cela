"""Which hosts a connection may ask, and whether a request asks one of them."""

import re
from typing import Any

from base.errors import RefusedError

_HOST = re.compile(r"(?:\*\.)?[a-z0-9-]+(?:\.[a-z0-9-]+)+")


def check_settings(settings: dict[str, Any]) -> None:
    """Checks a connection's own settings, as its file has them.

    Raises:
        ValueError: what is wrong with them.
    """
    for host in settings["hosts"]:
        if not _HOST.fullmatch(host):
            raise ValueError(f"{host!r} is not a host's name")


def check(request: dict[str, Any], settings: dict[str, Any]) -> str:
    """Returns the verdict on a request: this type only reads.

    Raises:
        RefusedError: it asks for a host the list does not name.
    """
    args = request["args"]
    if not 1 <= len(args) <= 2:
        raise RefusedError("a host check takes a host, and a path if one is wanted")
    for host in settings["hosts"]:
        if args[0] == host or (host[:2] == "*." and args[0].endswith(host[1:])):
            return "read"
    raise RefusedError(f"{args[0]} is not a host this connection may ask")
