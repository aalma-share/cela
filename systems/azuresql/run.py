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


def find(subscription: str | None = None) -> Outcome:
    """Returns the databases of one subscription, for the page to offer.

    With none it returns the subscriptions, for the owner to choose, from what the
    Azure CLI keeps on this machine: Azure is never asked about one nobody chose.

    Args:
        subscription: the id of the chosen one.
    """
    ran: list[dict[str, Any]] = []
    try:
        accounts = session.accounts(ran)
        if not accounts:
            why = "nobody is signed in: run az login in a terminal here, and look again"
            return Outcome("failed", why, ran=ran)
        _, several = session.users(accounts)
        if subscription is None:
            there = session.subscriptions(accounts)
            listed = [{"label": x["name"], "within": x["id"]} for x in there]
            none = None if listed else "the account signed in sees no subscription"
            return Outcome(
                "done" if listed else "failed", several or none, json.dumps(listed), ran
            )
        account = session.of_subscription(accounts, subscription)
    except (NotSignedInError, cli.NotThereError) as exc:
        return Outcome("failed", str(exc), ran=ran)
    # Only their names: the settings of a server take a command for each one.
    listed = cli.run(
        ["resource", "list", "--resource-type", _DATABASES, "--query", "[].id"]
        + ["--subscription", account["id"], "-o", "json"]
    )
    ran.append(listed.line)
    try:
        found, why = _connections(account, json.loads(listed.text)), None
    except (TypeError, ValueError):
        found, why = [], f"{account['name']} could not be read: {session.why(listed)}"
    if not found:
        why = why or f"no database of Azure SQL was found in {account['name']}"
        said = ". Also, ".join(x for x in (several, why) if x)
        return Outcome("failed", said, ran=ran)
    return Outcome("done", several, json.dumps(found), ran)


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
    token = _token(token_subscription(accounts, settings["subscription"]), ran)
    address = (
        f"Server=tcp:{settings['server']};Database={settings['database']};"
        "Encrypt=yes;TrustServerCertificate=no"
    )
    with sql.opened(address, attrs_before={_ACCESS_TOKEN: token}) as opened:
        yield sql, opened


def token_subscription(accounts: list[dict[str, Any]], given: str | None) -> str:
    """Returns the subscription that a token is asked with, which only says the tenant.

    Raises:
        NotSignedInError: the given one is not there, or nothing says which tenant.
    """
    if given is not None:
        return session.of_subscription(accounts, given)["id"]
    if len({x["tenant"].lower() for x in accounts}) > 1:
        raise NotSignedInError(
            f"{accounts[0]['user']} is in several tenants, and the connection does not"
            " say which: the owner writes in it, in the page, the id of any"
            " subscription in the tenant of this database"
        )
    # Named, and not left to the CLI: a terminal may choose another tenant meanwhile.
    return accounts[0]["id"]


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
