"""Runs a read of Azure, once it is sure of who is signed in and where."""

import json
from typing import Any

from base.names import connection_name
from base.systems import Outcome
from systems.azure import cli, factory, session
from systems.azure.check import command
from systems.azure.session import NotSignedInError

_SHOWN_GROUPS = 20
# What the CLI says when it does not have the extension.
_NOT_KNOWN = "'datafactory' is misspelled"
_GET_IT = (
    "the Azure CLI of this machine has no extension for it. In a terminal there:"
    " az extension add --name datafactory"
)


def run(request: dict[str, Any], settings: dict[str, Any], verdict: object) -> Outcome:
    """Runs the command that a request asks for. It only reads, whatever the verdict."""
    del verdict
    asked = command(request, settings)
    ran: list[dict[str, Any]] = []
    try:
        _signed_in(settings, asked.by_the_terminal, ran)
        if asked.failed_run:
            return _with_the_extension(factory.why(asked.failed_run, ran))
        read = cli.run(asked.args)
    except NotSignedInError as exc:
        return Outcome("refused", str(exc), ran=ran)
    except cli.NotThereError as exc:
        return Outcome("failed", str(exc), ran=ran)
    ran.append(read.line)
    return _with_the_extension(session.outcome(read, ran))


def _with_the_extension(outcome: Outcome) -> Outcome:
    """Returns how a read ended, and what to do if it needed the extension."""
    if outcome.outcome != "failed" or _NOT_KNOWN not in (outcome.why or ""):
        return outcome
    return Outcome("failed", f"Data Factory: {_GET_IT}", ran=outcome.ran)


def test(settings: dict[str, Any]) -> Outcome:
    """Says who is signed in, and reads the resource groups of the subscription."""
    subscription = settings["subscription"].lower()
    groups = ["group", "list", "--query", "[].name", "-o", "json"]
    versions = '["azure-cli", extensions.datafactory]'
    ran: list[dict[str, Any]] = []
    try:
        account = _signed_in(settings, False, ran)
        read = cli.run([*groups, "--subscription", subscription])
        version = cli.run(["version", "--query", versions, "-o", "json"])
    except (NotSignedInError, cli.NotThereError) as exc:
        return Outcome("failed", str(exc), ran=ran)
    ran += [read.line, version.line]
    of_the_cli, of_its_extension = (
        (None, None) if version.code else json.loads(version.text)
    )
    said = [
        f"Signed in as {account['user']}",
        f"Subscription {account['name']}, {subscription}",
        f"Azure CLI {of_the_cli or 'of a version it does not say'}",
    ]
    if of_its_extension:
        said.append(f"Data Factory, with the extension datafactory {of_its_extension}")
    elif of_the_cli:
        said.append(f"Data Factory is not read: {_GET_IT}")
    if read.code:
        return Outcome("failed", session.why(read), "\n".join(said), ran)
    names = json.loads(read.text)
    shown = ", ".join(names[:_SHOWN_GROUPS]) or "none that this account may see"
    if len(names) > _SHOWN_GROUPS:
        shown += f" and {len(names) - _SHOWN_GROUPS} more"
    said.append(f"Resource groups: {shown}")
    return Outcome("done", text="\n".join(said), ran=ran)


def find() -> Outcome:
    """Returns, as JSON, the subscriptions there are to make a connection of.

    Each has its name, the name a connection of it could have, and its settings.
    """
    ran: list[dict[str, Any]] = []
    try:
        accounts = session.accounts(ran)
    except (NotSignedInError, cli.NotThereError) as exc:
        return Outcome("failed", str(exc), ran=ran)
    if not accounts:
        why = "nobody is signed in: run az login in a terminal here, and look again"
        return Outcome("failed", why, ran=ran)
    users, several = session.users(accounts)
    there = session.subscriptions(accounts)
    found = [
        {
            "label": x["name"],
            "name": connection_name(x["name"]),
            "settings": {"subscription": x["id"], "signs_in_as": x["user"]},
        }
        for x in there
    ]
    if not found:
        none = (
            f"the account {users[0]} sees no subscription. If it was given one since it"
            " signed in, run az login again, and look again"
        )
        return Outcome("failed", several or none, ran=ran)
    return Outcome("done", several, json.dumps(found), ran)


def _signed_in(
    settings: dict[str, Any], by_the_terminal: bool, ran: list[dict[str, Any]]
) -> dict[str, Any]:
    """Returns the account of the connection's subscription, the only one signed in.

    Raises:
        NotSignedInError: there is another, it is not there, or nobody can tell.
    """
    who, subscription = settings["signs_in_as"], settings["subscription"]
    accounts = session.only(who, ran)
    own = session.of_subscription(accounts, subscription, settings["tenant"])
    chosen = {x["tenant"].lower() for x in accounts if x["chosen"]}
    if by_the_terminal and chosen != {own["tenant"].lower()}:
        raise NotSignedInError(
            "this command goes by the tenant chosen in the terminal, which is not this"
            " connection's: the owner runs az account set --subscription"
            f" {subscription.lower()} on this machine"
        )
    return own
