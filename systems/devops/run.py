"""Runs a read of Azure DevOps, once it is sure of who is signed in."""

import json
import tempfile
from pathlib import Path
from typing import Any

from base.systems import Outcome
from systems.azure import cli, session
from systems.azure.session import NotSignedInError
from systems.devops.check import command, images_of
from systems.devops.commands import AUDIENCE, HOST, NO_PAGE
from systems.devops.images import images

_SHOWN_PROJECTS = 20
# Where Microsoft says which organizations an account belongs to.
_ACCOUNT = "https://app.vssps.visualstudio.com/_apis"


def run(request: dict[str, Any], settings: dict[str, Any], verdict: object) -> Outcome:
    """Runs the command that a request asks for. It only reads, whatever the verdict."""
    del verdict
    args = command(request, settings)
    ran: list[dict[str, Any]] = []
    try:
        accounts = session.only(settings["signs_in_as"], ran)
        if number := images_of(request["args"]):
            return images(
                number,
                settings["organization"],
                Path(request["images"]),
                lambda asked: _az(asked, ran),
                ran,
            )
        read = _az(args, ran)
    except NotSignedInError as exc:
        return Outcome("refused", str(exc), ran=ran)
    except cli.NotThereError as exc:
        return Outcome("failed", str(exc), ran=ran)
    outcome = session.outcome(read, ran)
    if read.code and args[0] == "rest" and len({x["tenant"] for x in accounts}) > 1:
        why = (
            f"{outcome.why}. The account is in several tenants, and az rest goes by the"
            " one that the terminal has chosen: if it is not the organization's, the"
            " owner chooses a subscription of it with az account set"
        )
        return Outcome(outcome.outcome, why, ran=ran)
    return outcome


def test(settings: dict[str, Any]) -> Outcome:
    """Says who is signed in, and reads the names of the organization's projects."""
    who, address = settings["signs_in_as"], f"https://{HOST}/{settings['organization']}"
    projects = ["devops", "project", "list", "--query", "value[].name", "-o", "json"]
    versions = '["azure-cli", extensions."azure-devops"]'
    ran: list[dict[str, Any]] = []
    try:
        session.only(who, ran)
        version = _az(["version", "--query", versions, "-o", "json"], ran)
        if version.code:
            return Outcome("failed", session.why(version), ran=ran)
        of_the_cli, of_the_extension = json.loads(version.text)
        if not of_the_extension:
            why = (
                "the Azure CLI has no extension for Azure DevOps: in a terminal of this"
                " machine, az extension add --name azure-devops"
            )
            return Outcome("failed", why, ran=ran)
        read = _az([*projects, "--organization", address, "--detect", "false"], ran)
    except (NotSignedInError, cli.NotThereError) as exc:
        return Outcome("failed", str(exc), ran=ran)
    said = [
        f"Signed in as {who}",
        f"Organization {address}",
        f"Azure CLI {of_the_cli}, with its extension azure-devops {of_the_extension}",
    ]
    if read.code:
        return Outcome("failed", session.why(read), "\n".join(said), ran)
    names = json.loads(read.text)
    shown = ", ".join(names[:_SHOWN_PROJECTS]) or "none that this account may see"
    if len(names) > _SHOWN_PROJECTS:
        shown += f" and {len(names) - _SHOWN_PROJECTS} more"
    said.append(f"Projects: {shown}")
    return Outcome("done", text="\n".join(said), ran=ran)


def find() -> Outcome:
    """Returns, as JSON, the organizations there are to make a connection of.

    Each one is a `label`, a `name` for the connection and its `settings`.
    """
    ran: list[dict[str, Any]] = []
    try:
        users, several = session.users(session.accounts(ran))
        if several or not users:
            none = "nobody is signed in: run az login in a terminal of this machine"
            return Outcome("failed", several or none, ran=ran)
        me = _read("/profile/profiles/me", "id", ran)
        if not isinstance(me, str):
            return Outcome("failed", "Microsoft did not say who it is", ran=ran)
        names = _read(f"/accounts?memberId={me}", "value[].accountName", ran)
    except (NotSignedInError, cli.NotThereError) as exc:
        return Outcome("failed", str(exc), ran=ran)
    found = [
        {
            "label": name,
            "name": f"devops-{name.lower()}",
            "settings": {"organization": name, "signs_in_as": users[0]},
        }
        for name in sorted(names or [], key=str.lower)
    ]
    if not found:
        why = f"{users[0]} belongs to no organization of its tenant"
        return Outcome("failed", why, ran=ran)
    return Outcome("done", text=json.dumps(found), ran=ran)


def _read(address: str, query: str, ran: list[dict[str, Any]]) -> Any:
    """Reads one thing of who is signed in, outside any organization."""
    url = f"{_ACCOUNT}{address}{'&' if '?' in address else '?'}api-version=7.1"
    asked = ["rest", "--method", "GET", "--url", url, "--resource", AUDIENCE]
    asked += ["--headers", "=".join(NO_PAGE), "--query", query, "-o", "json"]
    read = _az(asked, ran)
    if read.code:
        raise NotSignedInError(session.why(read))
    try:
        return json.loads(read.text or "null")
    except ValueError:
        why = "Microsoft answered with something else than the organizations"
        raise NotSignedInError(why) from None


def _az(args: list[str], ran: list[dict[str, Any]]) -> cli.Ran:
    """Runs one command, with nothing of what the owner saved for Azure DevOps."""
    own = tempfile.gettempdir()
    read = cli.run(
        args,
        {
            # A personal token would read as whoever it is of, with no sign of it. The
            # extension looks for one in Windows' credentials and in a file of its own.
            "PYTHON_KEYRING_BACKEND": "keyring.backends.null.Keyring",
            "AZURE_DEVOPS_EXT_CONFIG_DIR": own,
            # What it keeps to ask less the next time, where it would send the token.
            "AZURE_DEVOPS_CACHE_DIR": own,
        },
    )
    ran.append(read.line)
    return read
