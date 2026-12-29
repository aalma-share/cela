"""What a connection of Azure SQL may ask: one read, of its own database.

The text is checked by the code of SQL Server, so that no rule is written twice.
"""

import re
from typing import Any

from systems.azure.check import check_id, check_login
from systems.sql.connect import check_name
from systems.sqlserver import check as sqlserver
from systems.sqlserver.check import Read

# The session's token is sent there, so it is only ever an address of Microsoft's. In
# ASCII: without it, the `i` of windows would also be one with no dot, of another owner.
_SERVER = re.compile(
    r"[a-z0-9](?:[a-z0-9.-]{0,180}[a-z0-9])?\.database\.windows\.net(?:,[0-9]{1,5})?",
    re.IGNORECASE | re.ASCII,
)


def check_settings(settings: dict[str, Any]) -> None:
    """Checks a connection's own settings, as its file has them.

    Raises:
        ValueError: what is wrong with them.
    """
    if not _SERVER.fullmatch(settings["server"]):
        raise ValueError("server is its whole name, ended in .database.windows.net")
    check_name("database", settings["database"])
    check_login(settings["signs_in_as"])
    if settings["subscription"] is not None:
        check_id("subscription", settings["subscription"])


def check(request: dict[str, Any], settings: dict[str, Any]) -> str:
    """Returns the verdict on a request: this type only reads.

    Raises:
        RefusedError: it is not a read, or not one of this server.
    """
    read(request, settings)
    return "read"


def read(request: dict[str, Any], settings: dict[str, Any]) -> Read:
    """Returns the read that a request asks for, once it passes.

    Raises:
        RefusedError: it does not.
    """
    del settings
    return sqlserver.read(request, {"linked_servers": None})
