"""Runs what reads a server, and says how it went."""

from typing import Any

from base.systems import Outcome
from systems.linux import check, ssh
from systems.linux.check import Command, Pipeline
from systems.linux.line import NOWHERE
from systems.linux.secret_names import secret_part

# With these a command says what it found, and not that it went wrong.
_SAYS = {
    **dict.fromkeys(("grep", "egrep", "fgrep", "diff", "cmp", "test", "pgrep"), {1}),
    **dict.fromkeys(("which", "fuser", "lsof", "false", "jq", "journalctl"), {1}),
    "systemctl": {1, 3},
    "getent": {2},
    # It answers with them.
    "airflow dags list-import-errors": {1},
}
# These say with the same number that something is wrong, and what it is beside it.
_SAYS_WHAT_IS_WRONG = ("fuser", "journalctl", "lsof", "systemctl")
# It went well, or it wrote to one that had already ended, as head does.
_NOT_SAID = (0, 141)
_NOT_THERE = 127
_SHOWN = 300


def run(request: dict[str, Any], settings: dict[str, Any], verdict: object) -> Outcome:
    """Runs what a request asks for. It only reads, whatever the verdict."""
    del verdict
    pipelines = check.pipelines(request)
    try:
        ran = ssh.run(pipelines, settings)
    except ssh.NotReachedError as exc:
        return Outcome("failed", str(exc))
    if ran.refused:
        return Outcome("refused", _refused(*ran.refused), ran=_line(pipelines, ran))
    return _outcome(pipelines, ran)


def _refused(kind: str, path: str) -> str:
    """Returns why the server itself did not read a file."""
    if kind == "secret":
        if part := secret_part(path):
            return check.secret(path, part)
        return f"{path} leads to what may hold a secret, so nothing was read"
    if kind == "folder":
        return (
            f"diff compares two files here, and {path} is a folder, where one may hold"
            " a secret. ls -lR says what is in each"
        )
    return (
        f"{path} is not a file, but a device, a queue or one that is gone, so nothing"
        " was read"
    )


def _outcome(pipelines: list[Pipeline], ran: ssh.Ran) -> Outcome:
    """Returns how it went, with what it brought even if a part of it went wrong."""
    each = [
        (command, status)
        for number, statuses in ran.ended.items()
        for command, status in zip(pipelines[number].commands, statuses, strict=True)
    ]
    why = [*_stopped(ran), *(_wrong(command, status) for command, status in each)]
    why = [x for x in why if x]
    went_well = not why
    empty = went_well and not ran.text
    unclear = [(x, y) for x, y in each if (empty or _unheard(x)) and not _wrong(x, y)]
    why = [f"{x.name} ended with {y}" for x, y in unclear if y not in _NOT_SAID] + why
    why = ["it brought nothing", *why] if empty else why
    if ran.said:
        # Also if all went well: it may say that there is more than what it brought.
        why = [*why[:-1], f"{why[-1]}, and said: {ran.said}" if why else ran.said]
    if any(command.searches for command, _ in each):
        why.append(
            "a search leaves out the files whose name says that they may hold a secret"
        )
    if ran.cut:
        why.append(
            f"only the first {ssh.MOST_BYTES:,} bytes are here: ask for less, with"
            " grep, or with | tail -n 100 for the end"
        )
    # What a part of it brought is of use: what went wrong is said beside it.
    outcome = "done" if went_well or ran.text else "failed"
    said = "; ".join(why) or None
    return Outcome(outcome, said, ran.text or None, _line(pipelines, ran))


def _stopped(ran: ssh.Ran) -> list[str]:
    """Returns why it was not gone through to the end, if it was not."""
    if ran.timed_out:
        return [
            f"it did not end in {ran.had} seconds, so it was stopped on the server:"
            " ask for less, such as one folder, or a file and not all of them"
        ]
    return [] if ran.whole else ["the connection was lost before it ended"]


def _wrong(command: Command, status: int) -> str:
    """Returns what went wrong with one command, or nothing."""
    program = command.name.split()[0]
    if status in _NOT_SAID:
        return ""
    if status in _SAYS.get(program, _SAYS.get(command.name, ())):
        return ""
    if status == _NOT_THERE and program != "airflow":
        return f"{program} is not on that server"
    return f"{command.name} ended with {status}"


def _unheard(command: Command) -> bool:
    """Returns whether it may have said of an error what nobody was given."""
    return command.errors == NOWHERE and command.name.split()[0] in _SAYS_WHAT_IS_WRONG


def _line(pipelines: list[Pipeline], ran: ssh.Ran) -> list[dict[str, Any]]:
    """Returns what is written down of what ran."""
    last = ran.ended[max(ran.ended)][-1] if ran.ended else None
    shown = check.shown(pipelines)
    shown = shown if len(shown) <= _SHOWN else f"{shown[:_SHOWN]}…"
    return [{"command": shown, "exit": last, "seconds": ran.seconds}]


def test(settings: dict[str, Any]) -> Outcome:
    """Says who it signs in as, which server it is, and whether it has Airflow."""
    pipelines = check.pipelines({"args": [_TEST], "file": None})
    try:
        ran = ssh.run(pipelines, settings)
    except ssh.NotReachedError as exc:
        return Outcome("failed", str(exc))
    if not ran.whole:
        return Outcome("failed", _outcome(pipelines, ran).why)
    lines = ran.text.splitlines()
    # Not every server has them all, and one that went wrong brought no line.
    user, name, system, up = (
        lines.pop(0) if ran.ended[at] == [0] and lines else "" for at in range(4)
    )
    system = system.partition("=")[2].strip('"')
    which = (name, f"with {system}" if system else "", up)
    said = [f"Signed in as {user}" if user else "Signed in"]
    said.append(", ".join(x for x in which if x))
    how = ran.ended[len(pipelines) - 1]
    if how == [0] and lines:
        said.append(f"Airflow {lines[-1]}")
    elif how == [_NOT_THERE]:
        said.append("No Airflow was found in it")
    else:
        why = f": {ran.said}" if ran.said else f", and it ended with {how[0]}"
        said.append(f"Its Airflow cannot be read{why}")
    return Outcome(
        "done", text="\n".join(x for x in said if x), ran=_line(pipelines, ran)
    )


# Each one brings a line, and the last one is of Airflow.
_TEST = (
    "id -un; hostname; grep ^PRETTY_NAME= /etc/os-release; uptime -p; airflow version"
)
