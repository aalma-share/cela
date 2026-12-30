"""What `cela list` answers: the connections there are, as their files are now."""

import difflib

from base.config import Connection, Connections, full_settings, working_with
from base.errors import RefusedError
from base.folders import Folders
from base.systems import systems

# PowerShell 5.1 takes a " away, and cmd, which runs Cela where cela.exe cannot, changes
# the others without a word.
_OR_IN_A_FILE = '. In a file, with --file, if it has any of & | < > ^ % or "'


def listing(here: Folders, connections: Connections, words: tuple[str, ...]) -> str:
    """Returns the connections that match every word, as the agent reads them.

    Never a server nor a login: the agent does not need them.
    """
    found = [x for x in connections.found.values() if matches(x, words)]
    parts = [_about(here, connection, connections) for connection in found]
    if not connections.found and not connections.mistakes:
        parts.append("There is no connection yet: the owner adds them on this machine.")
    elif not found:
        kinds = sorted({x.type for x in connections.found.values()})
        names = ", ".join(systems()[kind].name for kind in kinds) or "none"
        parts.append(f"No connection matches. The systems there are: {names}.")
    parts += _mistakes(connections)
    return "\n\n".join(parts)


def matches(connection: Connection, words: tuple[str, ...]) -> bool:
    """Whether every word is in what is searched of a connection, as in the page."""
    text = searched(connection)
    return all(word in text for word in " ".join(words).lower().split())


def searched(connection: Connection) -> str:
    """Returns what is searched of a connection, here and in the page."""
    said = (
        connection.name,
        systems()[connection.type].name,
        connection.environment,
        connection.about,
    )
    return " ".join(text for text in said if text).lower()


def unknown(connections: Connections, name: str) -> str:
    """Returns why a name that does not exist is refused, and which look like it."""
    names = {x.lower(): x for x in connections.found}
    close = difflib.get_close_matches(name.lower(), names, n=3, cutoff=0.6)
    close += [x for x in names if x not in close and name.lower() in x]
    said = [f"no connection is called {name}"]
    if close:
        said.append("these look like it: " + ", ".join(names[x] for x in close[:5]))
    said.append("cela list says which there are")
    return "; ".join([*said, *_mistakes(connections)])


def unusable(
    here: Folders, connection: Connection, connections: Connections
) -> str | None:
    """Returns why nothing may be asked of a connection, or None when it may."""
    system = systems()[connection.type]
    if connection.paused:
        return "it is paused: only the owner resumes it, in the page"
    if system.environment and connection.environment is None:
        return "it has no environment: it cannot be used until the owner gives it one"
    driver = system.library()
    if driver is not None and not driver.is_installed(here):
        return (
            f"its driver, {driver.name} {driver.version}, is not installed on this"
            " machine: only the owner installs it, in the page"
        )
    for field in system.fields:
        if field.of:
            used = working_with(connection, connections.found)
            name = connection.settings[field.key]
            if used is None:
                return f"the connection that it works with, {name}, is not there"
            if why := unusable(here, used, connections):
                return f"the connection that it works with, {name}, cannot be: {why}"
    try:
        system.terms(full_settings(connection, connections.found))
    except RefusedError as exc:
        return str(exc)
    return None


def _about(here: Folders, connection: Connection, connections: Connections) -> str:
    system = systems()[connection.type]
    lines = [connection.name, f"  system: {system.name}"]
    if connection.environment:
        lines.append(f"  environment: {connection.environment}")
    if connection.about:
        lines.append(f"  what is in it: {connection.about}")
    for field in system.fields:
        given = connection.settings[field.key]
        if field.listed and given is not None:
            shown = ", ".join(given) if field.list else given
            lines.append(f"  {field.label.lower()}: {shown}")
    lines.append(f"  may change: {', '.join(connection.allow) or 'nothing'}")
    usage = system.usage
    if why := unusable(here, connection, connections):
        lines.append(f"  cannot be used now: {why}")
    elif system.approves:
        settings = full_settings(connection, connections.found)
        usage, seconds = system.terms(settings)
        lines.append(
            f"  may take: {seconds} seconds. Give the command longer than that in your"
            " terminal, since one that is cut leaves its work halfway"
        )
    more = "" if system.file == "text" else _OR_IN_A_FILE
    lines.append(f"  ask: cela ask {connection.name} {usage}{more}")
    return "\n".join(lines)


def _mistakes(connections: Connections) -> list[str]:
    # Not what the mistake is: it can quote what the owner wrote there.
    return [
        f"The connections in {file} cannot be used until the owner corrects it:"
        " the page says what is wrong with it."
        for file in connections.mistakes
    ]
