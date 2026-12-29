"""Which commands of the Azure CLI a connection may run, and only in its subscription.

Nothing is asked of the CLI here: a command it would take otherwise than it is read here
is refused. What is let through still has the login's own permissions as its limit.
"""

import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import SplitResult

from base.errors import RefusedError
from systems.azure import arguments, kql
from systems.azure.arguments import decoded, quoted
from systems.azure.commands import (
    AUDIENCES,
    BY_THE_TERMINAL,
    COMMANDS,
    HEADERS,
    HOSTS,
    HOSTS_UNDER,
    IDS,
    IDS_OR_NAMES,
    LISTS,
    MANAGEMENT,
    PARAMETERS,
    PATHS,
    SECRET,
    TYPES,
    WHY,
    WORDS,
)

_GUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
_LOGIN = re.compile(r"[^\s@]+@[^\s@]+")
# A plain name goes into an address, as a key vault's does, so nothing in it may end it.
# Nor may it have quotes: some commands take them off, and '..' would go up after all.
_NAME = re.compile(r"[^/\\?#%'\"]*")
_PATH = re.compile(r"[\w.()~-]+(?:/[\w.()~-]+)*")
_ID = re.compile(r"(?:/[^/\\?#%]+)+/?")
# A subscription named anywhere: in an id, in an address, in a query.
_NAMED = re.compile(r"(?<![a-z0-9])subscriptions/+([^/?&#'\"\s,;)\]]*)", re.IGNORECASE)


@dataclass(frozen=True)
class Command:
    """A command that passed.

    Attributes:
        args: what follows `az`, with the connection's subscription where it has one.
        by_the_terminal: whether the CLI goes by the tenant the owner's terminal has
            chosen, whatever the subscription it is given.
        failed_run: the options of a request that is not the CLI's but Cela's own: why
            a run of Data Factory failed.
    """

    args: list[str]
    by_the_terminal: bool
    failed_run: dict[str, list[str]] | None = None


def check_settings(settings: dict[str, Any]) -> None:
    """Checks a connection's own settings, as its file has them.

    Raises:
        ValueError: what is wrong with them.
    """
    check_id("subscription", settings["subscription"])
    check_login(settings["signs_in_as"])
    if settings["tenant"] is not None:
        check_id("tenant", settings["tenant"])


def check_login(given: str) -> None:
    """Checks the account of `az login` that a connection works with.

    Raises:
        ValueError: it is not one.
    """
    if not _LOGIN.fullmatch(given):
        raise ValueError("signs_in_as is an account, such as reader@example.com")


def check_id(key: str, given: str) -> None:
    """Checks the id of a subscription or of a tenant.

    Raises:
        ValueError: it is not one.
    """
    if not _GUID.fullmatch(given.lower()):
        raise ValueError(
            f"{key} is its id and not its name: az account list -o table says it"
        )


def check(request: dict[str, Any], settings: dict[str, Any]) -> str:
    """Returns the verdict on a request: this type only reads.

    Raises:
        RefusedError: it is not one of the reads, or it is not of this subscription.
    """
    command(request, settings)
    return "read"


def command(request: dict[str, Any], settings: dict[str, Any]) -> Command:
    """Returns the command that a request asks for, once it passes.

    Raises:
        RefusedError: it does not.
    """
    args, own = request["args"], settings["subscription"].lower()
    if not args:
        raise RefusedError("no command was given, such as: group list -o table")
    for arg in args:
        _check_text(arg, own)
    name, given = arguments.given(args, LISTS)
    kql.check(" ".join(given.get("--analytics-query", [])))
    if name == "rest":
        by_the_terminal = _check_rest(given, own) != MANAGEMENT
    else:
        by_the_terminal = name in BY_THE_TERMINAL
        _check_values(name, given, own)
        _check_filters(args)
    if "--subscription" in COMMANDS[name]:
        args = [*args, *_subscription(given, own)]
    if name == WHY:
        _check_why(given)
        return Command(args, False, given | {"--subscription": [own]})
    return Command(args, by_the_terminal)


def _check_text(arg: str, own: str) -> None:
    for named in _NAMED.findall(decoded(arg)):
        if named and named.lower() != own:
            raise RefusedError(
                f"{quoted(named)} is not this connection's subscription: an id says"
                f" /subscriptions/{own}"
            )
    arguments.check_text(arg)


def _subscription(given: dict[str, list[str]], own: str) -> list[str]:
    """Returns what is added so that the command is of this subscription."""
    if "--subscription" not in given:
        return ["--subscription", own]
    if [x.lower() for x in given["--subscription"]] != [own]:
        raise RefusedError(
            "this connection reads its own subscription and no other: leave"
            " --subscription out, and Cela adds it"
        )
    return []


def _check_why(given: dict[str, list[str]]) -> None:
    """Checks that it has which run, and nothing that it would not heed."""
    needs = {"--resource-group", "--factory-name", "--run-id"}
    whole = all(len(given.get(option, [])) == 1 for option in needs)
    # It is what it answers with.
    json = given.get("--output", ["json"]) == ["json"]
    if not whole or not json or set(given) - needs - {"--subscription", "--output"}:
        raise RefusedError(
            f"{WHY} takes -g <group> --factory-name <factory> --run-id <the run's id>,"
            " and nothing else"
        )


def _check_pages(given: dict[str, list[str]]) -> None:
    """Checks that an answer that comes in pages says whether there is another."""
    if "continuationToken" not in "".join(given.get("--query", ["continuationToken"])):
        raise RefusedError(
            "a page of Data Factory may come empty and have more after it, so --query"
            ' has to bring continuationToken too, as in --query "{more:'
            ' continuationToken, found: value}". What it brings goes in'
            " --continuation-token to ask for the next page"
        )


def _check_filters(args: list[str]) -> None:
    """Checks that no filter, nor order, has another inside, which would be lost."""
    for option, values in arguments.split(args)[1]:
        keys = [x.partition("=")[0].lower() for x in values]
        if option in arguments.ADD_UP and any(
            keys.count(key) > 1 for key in ("operand", "order-by")
        ):
            raise RefusedError(
                f"each one goes with a {option} of its own: the CLI makes a single one,"
                " and wrong, of those that go together"
            )


def _check_values(name: str, given: dict[str, list[str]], own: str) -> None:
    for option, values in given.items():
        for value in values:
            _check_value(option, value, own)
    if name == "resource show":
        _check_resource(given, own)
    if name.startswith("datafactory ") and "--continuation-token" in COMMANDS[name]:
        _check_pages(given)


def _check_value(option: str, value: str, own: str) -> None:
    """Checks that a value is of the kind its option takes."""
    if option in WORDS:
        return
    if option == "--location" and " " in value:
        # The CLI looks for its short name in the subscription that the owner's terminal
        # has chosen, whatever --subscription says.
        raise RefusedError(
            f"{option} has {quoted(value)}: a region is written as westeurope, with no"
            " spaces"
        )
    if option in IDS and ("/" in value or option not in IDS_OR_NAMES):
        # What has no subscription before it is above this one, or of the whole tenant.
        if not _ID.fullmatch(value) or not _is_under(value, own):
            raise RefusedError(
                f"{option} is of this connection's subscription, so it begins with"
                f" /subscriptions/{own}, and has no ? # % nor two / together"
            )
    elif option in PATHS:
        if not _PATH.fullmatch(value):
            raise RefusedError(f"{option} has {quoted(value)}, which is not a name")
    elif not _NAME.fullmatch(value):
        raise RefusedError(
            f"{option} has {quoted(value)}: a name has no quotes, nor / \\ ? # %"
        )


def _is_under(path: str, own: str) -> bool:
    return f"{path.lower()}/".startswith(f"/subscriptions/{own}/")


def _check_resource(given: dict[str, list[str]], own: str) -> None:
    """Checks the type of what `az resource show` reads, as the CLI finds it."""
    if "--ids" in given:
        for path in given["--ids"]:
            _check_type(path)
        return
    one = {option: "/".join(values) for option, values in given.items()}
    kind, above = one.get("--resource-type", ""), one.get("--parent", "")
    service = one.get("--namespace", "")
    if not service and not above:
        service, _, kind = kind.partition("/")
    if not service or not kind or "/" in kind:
        raise RefusedError(
            "az resource show runs with --ids, or with -g, --name and --resource-type,"
            " such as Microsoft.Web/sites, and with --namespace and --parent for one"
            " that is inside another"
        )
    path = [service, *above.split("/"), kind] if above else [service, kind]
    _check_type("/".join([f"/subscriptions/{own}/providers", *path, "one"]))


def _check_type(path: str) -> None:
    """Checks that a resource, or a list, is of a type that may be read whole."""
    parts = path.lower().strip("/").split("/")[2:]
    if "providers" in parts:
        # The last one: what is of another resource, as a role is, has two.
        parts = parts[len(parts) - parts[::-1].index("providers") :]
        kind = "/".join([*parts[:1], *parts[1::2]]) or "providers"
    else:
        kind = "/".join(parts[::2])
    if kind not in TYPES:
        raise RefusedError(
            f"{quoted(kind)} is not one of the types of resource that are read whole,"
            " since some answer with a credential: if this one does not, the owner can"
            " ask for it to be added"
        )


def _check_rest(given: dict[str, list[str]], own: str) -> str:
    """Checks an `az rest`, and returns the host it goes to."""
    address, parameters = arguments.check_rest(given, AUDIENCES, HEADERS)
    _check_address(address, own)
    for name, value in parameters:
        arguments.check_parameter(name, PARAMETERS)
        if name.lower() == "query":
            kql.check(value)
            kql.check(decoded(value))
    return address.netloc


def _check_address(address: SplitResult, own: str) -> None:
    """Checks where the session's token would go, and what it would bring."""
    host = address.netloc
    _check_host(host)
    # As it is written: the CLI looks there for whose token it takes.
    if host == MANAGEMENT and not _is_under(address.path, own):
        raise RefusedError(
            f"on {host} the path begins with /subscriptions/{own}, this connection's"
        )
    path = decoded(address.path)
    if "//" in path:
        raise RefusedError("the address has two / together")
    if host == MANAGEMENT:
        _check_type(path)
    elif secret := next(filter(names_a_secret, path.split("/")), None):
        raise RefusedError(f"the address names a credential in {quoted(secret)}")


def _check_host(host: str) -> None:
    if host not in HOSTS and host.partition(".")[2] not in HOSTS_UNDER:
        raise RefusedError(
            f"az rest would send the owner's token to {quoted(host)}, which is not one"
            f" of: {', '.join(sorted(HOSTS) + [f'*.{x}' for x in sorted(HOSTS_UNDER)])}"
        )


def names_a_secret(text: str) -> bool:
    """Whether a name has in it one of a credential."""
    return any(part in text.lower() for part in SECRET)
