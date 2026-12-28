"""Which hosts a connection may ask, and whether a request asks one of them."""

import re
from typing import Any

from base.errors import RefusedError

# A DNS name: labels of letters, digits and hyphens.
_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
_HOST = re.compile(rf"(?=.{{1,253}}$)(?:{_LABEL}\.)+{_LABEL}")
# With no query, so that nothing but where to look is sent.
_PATH = re.compile(r"/[A-Za-z0-9._~/-]{0,200}")


def check_settings(settings: dict[str, Any]) -> None:
    """Checks a connection's own settings, as its file has them.

    Raises:
        ValueError: what is wrong with them.
    """
    for pattern in settings["hosts"]:
        name = pattern.removeprefix("*.")
        if not _is_host(name):
            raise ValueError(
                f"{pattern[:80]!r} is not a host's name, such as pypi.org or"
                " *.example.com"
            )


def check(request: dict[str, Any], settings: dict[str, Any]) -> str:
    """Returns the verdict on a request: this type only reads.

    Raises:
        RefusedError: it asks for something else, or a host the list does not name.
    """
    target(request, settings)
    return "read"


def target(request: dict[str, Any], settings: dict[str, Any]) -> tuple[str, str]:
    """Returns the host and the path a request asks for, once both pass.

    Raises:
        RefusedError: either does not.
    """
    args = request["args"]
    if not 1 <= len(args) <= 2:
        raise RefusedError("a network check takes a host, and a path if one is wanted")
    host, path = args[0].lower().rstrip("."), (args[1] if len(args) == 2 else "/")
    if not _is_host(host):
        raise RefusedError(
            "that is not a host's name: it goes alone, with no https:// and no port"
        )
    if not _PATH.fullmatch(path):
        raise RefusedError(
            "that is not a path that may be asked: it begins with / and has letters,"
            " digits and . _ ~ / - only"
        )
    if not any(_matches(host, pattern.lower()) for pattern in settings["hosts"]):
        raise RefusedError(
            f"{host} is not a host this connection may ask: it may ask"
            f" {', '.join(settings['hosts'])}"
        )
    return host, path


def _is_host(name: str) -> bool:
    # A last label of digits alone is an address, whose owner no name tells.
    return _HOST.fullmatch(name) is not None and not name.rpartition(".")[2].isdigit()


def _matches(host: str, pattern: str) -> bool:
    if pattern.startswith("*."):
        return host.endswith(pattern[1:])
    return host == pattern
