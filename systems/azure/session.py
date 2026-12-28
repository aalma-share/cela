"""Who is signed in to the Azure CLI of this machine, and how a read of it ended.

The session is the one the owner's terminal uses. It is looked at before each request,
and never changed: Cela does not sign in, sign out nor choose a subscription.
"""

import json
from typing import Any

from base.systems import Outcome
from systems.azure import cli

# It reads what the session keeps on this machine, and asks nothing of Azure.
_ACCOUNTS = [
    *("account", "list", "--all", "-o", "json", "--query"),
    "[].{id:id,name:name,tenant:tenantId,user:user.name,chosen:isDefault}",
]
_MAX_TEXT = 50 * 1024


class NotSignedInError(Exception):
    """Who is signed in is not who the connection asks for."""


def accounts(ran: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Returns every subscription there is, each with the account that sees it.

    Args:
        ran: where what is run is added, for the activity.

    Raises:
        NotSignedInError: nobody can tell.
    """
    listed = cli.run(_ACCOUNTS)
    ran.append(listed.line)
    try:
        found = json.loads(listed.text) if listed.code == 0 else None
        texts = ("id", "name", "tenant", "user")
        if all(isinstance(x[key], str) for x in found for key in texts):
            return found
    except (KeyError, TypeError, ValueError):
        pass
    raise NotSignedInError(
        "the Azure CLI does not say who is signed in, so nothing was asked of Azure"
        + (f": {listed.said}" if listed.said else "")
    )


def only(who: str, ran: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Returns what `accounts` does, once the only one signed in is this account.

    Raises:
        NotSignedInError: there is another, nobody is, or nobody can tell.
    """
    found = accounts(ran)
    if not found:
        raise NotSignedInError(
            "nobody is signed in: the owner runs az login on this machine"
        )
    others = sorted({x["user"] for x in found if x["user"].lower() != who.lower()})
    if others:
        raise NotSignedInError(
            f"this connection works only with {who} alone, and these are signed in too:"
            f" {', '.join(others)}. On this machine, the owner runs"
            f" {' and '.join(f'az logout --username {x}' for x in others)}"
        )
    return found


def users(found: list[dict[str, Any]]) -> tuple[list[str], str | None]:
    """Returns the accounts signed in, and what to say if there are several."""
    each = sorted({x["user"] for x in found}, key=str.lower)
    if len({user.lower() for user in each}) < 2:
        return each, None
    return each, (
        f"several accounts are signed in: {', '.join(each)}. A connection works"
        " only while its own is the only one, so sign out the others in a terminal,"
        " with az logout --username and the account"
    )


def subscriptions(found: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Returns the subscriptions among what `accounts` found, by their names.

    The CLI keeps each one once, so its tenant never has to be said.
    """
    # A tenant with no subscription is listed too, with its own id in the place of one.
    there = [x for x in found if x["id"] != x["tenant"]]
    return sorted(there, key=lambda x: x["name"].lower())


def of_subscription(
    found: list[dict[str, Any]], subscription: str, tenant: str | None = None
) -> dict[str, Any]:
    """Returns the account of one subscription, among what `accounts` found.

    Raises:
        NotSignedInError: it is not there.
    """
    own = [x for x in found if x["id"].lower() == subscription.lower()]
    if tenant:
        own = [x for x in own if x["tenant"].lower() == tenant.lower()]
    if own:
        return own[0]
    where = f" in the tenant {tenant}" if tenant else ""
    raise NotSignedInError(
        f"the subscription {subscription.lower()}{where} is not one of"
        f" {found[0]['user']}'s: the owner looks at az account list on this machine"
    )


def outcome(read: cli.Ran, ran: list[dict[str, Any]]) -> Outcome:
    """Returns how a read ended, with what it brought cut where it is too long."""
    if read.code:
        return Outcome("failed", why(read), ran=ran)
    if len(read.text) <= _MAX_TEXT:
        return Outcome("done", text=read.text, ran=ran)
    cut = (
        f"only the first {_MAX_TEXT:,} of its {len(read.text):,} characters are here:"
        " ask for less, with --query, with --top where the command takes it, or with"
        " startLine and endLine in the address of a log"
    )
    return Outcome("done", cut, read.text[:_MAX_TEXT], ran)


def why(read: cli.Ran) -> str:
    """Returns why a read did not go well."""
    said = read.said or f"az ended with the code {read.code}"
    if read.sign_in:
        return (
            "the session has ended, or asks for more: the owner runs az login on this"
            f" machine. It said: {said}"
        )
    return said
