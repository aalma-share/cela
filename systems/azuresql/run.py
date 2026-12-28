"""Reads a database of Azure SQL, with the session of the Azure CLI of this machine."""

import contextlib
import json
import re
import struct
from collections.abc import Iterator
from dataclasses import replace
from types import ModuleType
from typing import Any

from base.names import connection_name
from base.systems import Outcome
from systems.azure import cli, session
from systems.azure.session import NotSignedInError
from systems.azuresql.check import read
from systems.sql.answer import NotReachedError

# Whose token it needs: Microsoft's own name of Azure SQL, the same everywhere.
_RESOURCE = "https://database.windows.net/"
# Where the driver of Microsoft takes a token: SQL_COPT_SS_ACCESS_TOKEN.
_ACCESS_TOKEN = 1256
_DATABASES = "Microsoft.Sql/servers/databases"
_ID = re.compile(r"(?i).*/servers/([^/]+)/databases/([^/]+)")


def run(request: dict[str, Any], settings: dict[str, Any], verdict: object) -> Outcome:
    """Runs the read that a request asks for. It only reads, whatever the verdict."""
    del verdict
    asked = read(request, settings)
    ran: list[dict[str, Any]] = []
    try:
        with _connected(settings, ran) as (sql, opened):
            return replace(sql.ask(opened, asked), ran=ran)
    except NotSignedInError as exc:
        return Outcome("refused", str(exc), ran=ran)
    except (cli.NotThereError, NotReachedError) as exc:
        return Outcome("failed", str(exc), ran=ran)


def test(settings: dict[str, Any]) -> Outcome:
    """Says who it signs in as, where, and whether that account could also write."""
    ran: list[dict[str, Any]] = []
    try:
        with _connected(settings, ran) as (sql, opened):
            said = sql.who(opened)
    except (NotSignedInError, cli.NotThereError, NotReachedError) as exc:
        return Outcome("failed", str(exc), ran=ran)
    return Outcome("done", text="\n".join(said), ran=ran)


def find() -> Outcome:
    """Returns the databases that this machine's `az login` sees, for the page to offer.

    Each has its name, the name a connection of it could have, and its settings.
    """
    ran: list[dict[str, Any]] = []
    found: list[dict[str, Any]] = []
    unread: list[str] = []
    try:
        accounts = session.accounts(ran)
        _, several = session.users(accounts)
        for account in session.subscriptions(accounts):
            # Only their names: the settings of a server take a command for each one.
            listed = cli.run(
                ["resource", "list", "--resource-type", _DATABASES, "--query", "[].id"]
                + ["--subscription", account["id"], "-o", "json"]
            )
            ran.append(listed.line)
            try:
                found += _connections(account, json.loads(listed.text))
            except (TypeError, ValueError):
                unread.append(f"{account['name']}: {session.why(listed)}")
    except (NotSignedInError, cli.NotThereError) as exc:
        return Outcome("failed", str(exc), ran=ran)
    if not accounts:
        why = "nobody is signed in: run az login in a terminal here, and look again"
        return Outcome("failed", why, ran=ran)
    said = [several] if several else []
    if unread:
        said.append(f"not every subscription could be read. {'; '.join(unread)}")
    elif not found:
        said.append("no database of Azure SQL was found")
    why = ". Also, ".join(said) or None
    if not found:
        return Outcome("failed", why, ran=ran)
    return Outcome("done", why, json.dumps(found), ran)


def _connections(account: dict[str, Any], ids: list[str]) -> list[dict[str, Any]]:
    """Returns a connection for each database of a subscription, but for `master`."""
    names = [found.groups() for each in ids if (found := _ID.fullmatch(each))]
    return [
        {
            "label": f"{database}, in {server}",
            "name": connection_name(f"{database}-{server}"),
            "settings": {
                "server": f"{server}.database.windows.net",
                "database": database,
                "subscription": account["id"],
                "signs_in_as": account["user"],
            },
        }
        for server, database in sorted(names, key=lambda x: (x[0], x[1].lower()))
        if database.lower() != "master"
    ]


@contextlib.contextmanager
def _connected(
    settings: dict[str, Any], ran: list[dict[str, Any]]
) -> Iterator[tuple[ModuleType, Any]]:
    """Gives the code that reads a SQL Server, and a session of the right account.

    Raises:
        NotSignedInError: there is another account, or the session gives no token.
        NotReachedError: the server was not reached, or did not let in.
    """
    # Not at the top: `find` runs with no driver, and this one needs it.
    from systems.sqlserver import run as sql

    accounts = session.only(settings["signs_in_as"], ran)
    session.of_subscription(accounts, settings["subscription"])
    token = _token(settings["subscription"], ran)
    address = (
        f"Server=tcp:{settings['server']};Database={settings['database']};"
        "Encrypt=yes;TrustServerCertificate=no"
    )
    with sql.opened(address, attrs_before={_ACCESS_TOKEN: token}) as opened:
        yield sql, opened


def _token(subscription: str, ran: list[dict[str, Any]]) -> bytes:
    """Returns what lets the session in for an hour, as the driver takes it.

    It is asked for each request, kept nowhere, and in nothing that is written down.

    Raises:
        NotSignedInError: the session gives none.
    """
    given = cli.run(
        ["account", "get-access-token", "--resource", _RESOURCE, "--subscription"]
        + [subscription, "--query", "accessToken", "-o", "tsv"]
    )
    ran.append(given.line)
    if given.code or not given.text.strip():
        raise NotSignedInError(session.why(given))
    token = given.text.strip().encode("utf-16-le")
    return struct.pack(f"<I{len(token)}s", len(token), token)
