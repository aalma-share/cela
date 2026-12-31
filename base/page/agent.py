"""What the agent may do by itself in each repository, as its harness reads it.

The harness is Claude Code, alone or as the Claude agent of VS Code. Its permissions
are in three files, and only the one that goes with the repository is ever changed: by
the owner's click, and only the rules that they saw.
"""

import copy
import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from base import files, json_edit
from base.config import ConfigError, read_toml, toml_text
from base.config_edit import Seen
from base.errors import CelaError
from base.folders import Folders
from base.systems import systems
from base.text import one_line

LISTS = ("deny", "ask", "allow")
# The harness passes over a whole file that has another one.
MODES = (
    "default",
    "manual",
    "acceptEdits",
    "plan",
    "auto",
    "dontAsk",
    "bypassPermissions",
)
# What is only the owner's in Cela, by both of its programs.
OWN = tuple(
    f"{program} {word}"
    for word in ("page", "sign-in", "update", "back")
    for program in ("cela.exe", "cela.cmd")
)
_SHELLS = {"Bash": "Git Bash", "PowerShell": "PowerShell"}
_SHELL_RULE = re.compile(r"(Bash|PowerShell)\((.*)\)", re.DOTALL)
# What a rule means something else by.
_COMMAND = re.compile(r"[^()*\x00-\x1f]{1,200}")
# The rules of the files that are not of the repository are only shown, and a whole
# command that was once let through may be very long.
_MOST_SHOWN = 100
_MAX_BYTES = 1024 * 1024


class AgentError(CelaError):
    """What the owner asked for of a repository could not be done."""


@dataclass(frozen=True)
class Settings:
    """One file of the harness, as it is now.

    Attributes:
        of: whose it is: `repository`, `local` or `yours`.
        data: its bytes, or None when it is not there.
        value: what it says; nothing when it cannot be read.
        why: why it cannot be read, or None.
    """

    of: str
    path: Path
    data: bytes | None
    value: dict[str, Any]
    why: str | None

    def rules(self, name: str) -> list[str]:
        return self.value.get("permissions", {}).get(name, [])


def repositories(folders: Folders) -> list[Path]:
    """Returns the folders that the owner named.

    Raises:
        ConfigError: their file has a mistake.
    """
    try:
        named = read_toml(folders.agents_file).get("repositories", [])
    except FileNotFoundError:
        return []
    if not isinstance(named, list) or not all(isinstance(x, str) for x in named):
        raise ConfigError("agents.toml has a mistake: repositories is a list of texts")
    return [Path(each) for each in named]


def watched(folders: Folders) -> list[Path]:
    """Returns the folders whose files the view is made of."""
    try:
        named = repositories(folders)
    except ConfigError:
        named = []
    return [each / ".claude" for each in (_home(folders), *named)]


def shown(folders: Folders, connected: Iterable[str]) -> dict[str, Any]:
    """Returns the view: what each repository's files say, against the connections.

    Args:
        folders: this machine's `cela`.
        connected: the types that have a connection.
    """
    try:
        named = repositories(folders)
    except ConfigError as exc:
        return {"why": str(exc), "repositories": []}
    sets = _sets(connected)
    return {
        "why": None,
        "repositories": [_repository(folders, each, sets) for each in named],
    }


def name(folders: Folders, folder: str, forget: bool) -> None:
    """Adds a repository to those that the page shows, or takes it out of them.

    Raises:
        CelaError: it is not a repository's folder, or it could not be written.
    """
    try:
        before = files.read(folders.agents_file)
    except FileNotFoundError:
        before = None
    except OSError as exc:
        raise ConfigError(f"{folders.agents_file} cannot be read: {exc}") from None
    named = repositories(folders)
    if forget:
        named = [each for each in named if str(each) != folder]
    else:
        # As Windows copies a path, between quotes.
        named.append(_new(folders, Path(folder.strip().strip('"')), named))
    lines = "".join(f"  {toml_text(str(each))},\n" for each in named)
    text = (
        "# The repositories whose agent's permissions the page shows, and changes when"
        f" you say so.\nrepositories = [\n{lines}]\n"
    )
    try:
        files.write_over(folders.agents_file, text.encode("utf-8"), before)
    except OSError as exc:
        raise ConfigError(f"{folders.agents_file} cannot be written: {exc}") from None


def change(folders: Folders, given: dict[str, Any]) -> dict[str, Any]:
    """Says what a change of a repository's file would be, and makes it if asked to.

    Args:
        folders: this machine's `cela`.
        given: the `repository`; the `list`, one of LISTS; and either the `programs` of
            a type, or a `command`, to add to it, or the `rules` to take out. With
            `save`, the change is made, if the file still has the `mark` given.

    Returns:
        The rules `added` and `removed`, the ones `before` the added, those that let
        through what is taken out, as `allows`, and the file's `mark`. Nothing else of
        the file, which may hold a secret.

    Raises:
        CelaError: it cannot be changed so, or changed meanwhile.
    """
    folder = next(
        (x for x in repositories(folders) if str(x) == given.get("repository")), None
    )
    if folder is None:
        raise AgentError("that repository is not in the page any more: look again")
    which = given.get("list")
    if which not in LISTS:
        raise AgentError(f"the list is one of {', '.join(LISTS)}")
    read = _files(folders, folder)
    own = read[0]
    if own.why:
        raise AgentError(f"{own.path} was not changed: {own.why}")
    mark = Seen(own.data).mark()
    if given.get("save") is True and given.get("mark") != mark:
        raise files.ChangedError(
            f"{own.path} changed since the page showed it, so nothing was saved: look"
            " at it as it is now"
        )
    there = own.rules(which)
    removed = _asked_out(given, there)
    added = [] if removed else _asked_in(given, there)
    _write(own, which, added, removed, given.get("save") is True)
    loosens = removed and which != "allow"
    return {
        "mark": mark,
        "file": str(own.path),
        "before": [one_line(rule) for rule in there[-2:]] if added else [],
        "added": added,
        "removed": [one_line(rule) for rule in removed],
        "allows": _let_through(read, removed) if loosens else [],
    }


def _write(
    own: Settings, which: str, added: list[str], removed: list[str], save: bool
) -> None:
    """Makes the new text, and looks that only this list changed, before writing it."""
    text = (own.data or b"{}\n").decode("utf-8")
    # Kept as it is: the harness reads a file with one.
    start = text[: len(text) - len(text.removeprefix("\ufeff"))]
    text = text.removeprefix("\ufeff")
    keys = ("permissions", which)
    edit = json_edit.take if removed else json_edit.add
    new = edit(text, keys, removed or added)
    wanted = copy.deepcopy(own.value)
    rules = wanted.setdefault("permissions", {}).setdefault(which, [])
    rules[:] = [rule for rule in rules if rule not in removed] + added
    if json.loads(new) != wanted:
        raise AgentError(f"{own.path} is written in a way that only you can change")
    if not save:
        return
    try:
        files.write_over(own.path, (start + new).encode("utf-8"), own.data)
    except OSError as exc:
        raise AgentError(f"{own.path} cannot be written: {exc}") from None


def _asked_in(given: dict[str, Any], there: list[str]) -> list[str]:
    """Returns the rules to add, without those that the list already has."""
    programs, command = given.get("programs"), given.get("command")
    if programs is not None:
        known = {*(x.programs for x in systems().values() if x.programs), OWN}
        if not isinstance(programs, list) or tuple(programs) not in known:
            raise AgentError("no type of system has those programs")
        wanted = _rules_of(programs)
    else:
        text = command.strip() if isinstance(command, str) else ""
        if not _COMMAND.fullmatch(text) or text.endswith(":"):
            raise AgentError(
                "write what the command begins with, such as git push, in one line and"
                " with no ( ) nor *"
            )
        wanted = [f"{shell}({text} *)" for shell in _SHELLS]
    has = {_plain(rule) for rule in there}
    added = [rule for rule in wanted if rule not in has]
    if not added:
        raise AgentError("the file says that already")
    return added


def _asked_out(given: dict[str, Any], there: list[str]) -> list[str]:
    rules = given.get("rules")
    if rules is None:
        return []
    if not isinstance(rules, list) or not rules:
        raise AgentError("it does not say which rules")
    if any(rule not in there for rule in rules):
        raise AgentError("the file does not say that any more: look again")
    return rules


def _rules_of(programs: Iterable[str]) -> list[str]:
    """Returns the rules that refuse some programs, by the names of their files.

    In PowerShell the name alone is enough. In Git Bash the name with its ending is
    another command. Both shells always, since rules only for Git Bash may take the
    other one away from the agent.
    """
    rules: dict[str, None] = {}
    for program in programs:
        rules |= {f"{shell}({_name(program)} *)": None for shell in _SHELLS}
        rules[f"Bash({program} *)"] = None
    return list(rules)


def _name(program: str) -> str:
    """Returns how a program is usually called: `ssh` for `ssh.exe`."""
    file, space, word = program.partition(" ")
    return file.partition(".")[0] + space + word


def _plain(rule: str) -> str:
    """Returns a rule as this module writes it: `ssh:*` is another way for `ssh *`."""
    return f"{rule[:-3]} *)" if rule.endswith(":*)") else rule


def _refuses(rule: str, wanted: str) -> bool:
    """Whether a rule refuses all that the wanted one would. In doubt, it does not."""
    shell, _, command = wanted.removesuffix(" *)").partition("(")
    tool, begins, of = _plain(rule).partition("(")
    if shell == "PowerShell":
        of, command = of.lower(), command.lower()
    # The name of the tool counts only as the harness writes it.
    wide = ("*)", f"{command} *)", f"{command}*)")
    return tool == shell and (not begins or of in wide)


def _sets(connected: Iterable[str]) -> dict[tuple[str, ...], list[str]]:
    """Returns the programs that go round Cela, with the types that they reach."""
    found: dict[tuple[str, ...], list[str]] = {}
    for kind in sorted(set(connected)):
        if programs := systems()[kind].programs:
            found.setdefault(programs, []).append(kind)
    return found | {OWN: []}


def _repository(
    folders: Folders, folder: Path, sets: dict[tuple[str, ...], list[str]]
) -> dict[str, Any]:
    read = _files(folders, folder)
    own = read[0]
    value = own.value
    # Each only counted or named: what they hold may be a secret.
    env, hooks = value.get("env"), value.get("hooks")
    modes = [(x.value.get("permissions", {}).get("defaultMode"), x.of) for x in read]
    more = value.get("permissions", {}).get("additionalDirectories")
    return {
        "folder": str(folder),
        "name": folder.name or str(folder),
        "file": str(own.path),
        "whys": [f"{x.path}: {x.why}" for x in read if x.why],
        "changes": own.why is None,
        "sets": [_set(programs, kinds, read) for programs, kinds in sets.items()],
        "rules": {name: _rows(read, name) for name in LISTS},
        "variables": [one_line(x) for x in env] if isinstance(env, dict) else [],
        "hooks": [one_line(x) for x in hooks] if isinstance(hooks, dict) else [],
        "folders": len(more or []),
        "modes": [{"mode": mode, "of": of} for mode, of in modes if mode],
    }


def _set(
    programs: tuple[str, ...], kinds: list[str], read: list[Settings]
) -> dict[str, Any]:
    """Returns whether a set of programs is refused, by the text of the rules."""
    wanted = _rules_of(programs)
    refused = [rule for file in read for rule in file.rules("deny")]
    missing = [x for x in wanted if not any(_refuses(rule, x) for rule in refused)]
    state = "blocked" if not missing else "part"
    if len(missing) == len(wanted):
        state = "open"
    if missing and any(file.why for file in read):
        state = "unknown"
    return {
        "programs": programs,
        "names": list(dict.fromkeys(_name(program) for program in programs)),
        "types": kinds,
        "state": state,
        "missing": missing if state == "part" else [],
        "rules": [rule for rule in read[0].rules("deny") if _plain(rule) in wanted],
    }


def _rows(read: list[Settings], name: str) -> list[dict[str, Any]]:
    """Returns the rules of a list, the same one of both shells as one row."""
    rows: dict[tuple[str, ...], dict[str, Any]] = {}
    for file in read:
        for rule in file.rules(name):
            match = _SHELL_RULE.fullmatch(_plain(rule))
            text = match[2] if match else rule
            row = rows.setdefault(
                (file.of, "shell" if match else "", text),
                {"text": _shown(text, file), "in": [], "of": file.of, "rules": []},
            )
            if match and _SHELLS[match[1]] not in row["in"]:
                row["in"].append(_SHELLS[match[1]])
            if file.of == "repository":
                row["rules"].append(rule)
    return list(rows.values())


def _shown(text: str, file: Settings) -> str:
    text = one_line(text)
    if file.of == "repository" or len(text) <= _MOST_SHOWN:
        return text
    return f"{text[:_MOST_SHOWN]}…"


def _let_through(read: list[Settings], removed: list[str]) -> list[dict[str, str]]:
    """Returns the rules that may let run without a question what these held back.

    What a rule covers is for the harness to say. Here only those that are clearly of
    something else are left out: another tool, or a command of another program.
    """
    return [
        {"text": _shown(rule, file), "of": file.of}
        for file in read
        for rule in file.rules("allow")
        if any(_may_meet(rule, each) for each in removed)
    ]


def _may_meet(one: str, other: str) -> bool:
    (tool, word, whole), (its_tool, its_word, its_whole) = map(_beginning, (one, other))
    if "*" in tool + its_tool:
        return True
    if tool != its_tool:
        return False
    if tool not in _SHELLS:
        return True
    if tool == "PowerShell" and not {word, its_word} & _no_other_name():
        # `rm` and `del` are both Remove-Item, and a rule for one is of them all.
        return True
    if whole and its_whole:
        return word == its_word
    return word.startswith(its_word) or its_word.startswith(word)


def _no_other_name() -> set[str]:
    """Returns the programs that PowerShell is known to have no other name for."""
    programs = [*OWN, *(x for kind in systems().values() for x in kind.programs)]
    return {x.partition(".")[0].lower() for x in programs if "." in x}


def _beginning(rule: str) -> tuple[str, str, bool]:
    """Returns a rule's tool, the first word of its command, and if that is whole."""
    tool, _, of = _plain(rule).removesuffix(")").partition("(")
    if tool.startswith("mcp__"):
        return "mcp", "", False
    if tool in ("Write", "NotebookEdit"):
        # What a rule for Edit is of too.
        tool = "Edit"
    if re.fullmatch(r"\w+:\S+", of):
        # How the tool is called, such as in the background, and not a command.
        of = "*"
    word, wild, _ = (of.split() or ["*"])[0].lower().partition("*")
    return tool, word.partition(".")[0], not wild


def _files(folders: Folders, folder: Path) -> list[Settings]:
    """Reads the three files that say what the agent may do there, its own one first."""
    own = folder / ".claude"
    return [
        _read("repository", own / "settings.json", folder),
        _read("local", own / "settings.local.json", folder),
        _read("yours", _home(folders) / ".claude" / "settings.json", _home(folders)),
    ]


def _read(of: str, path: Path, folder: Path) -> Settings:
    data, value, why = None, {}, None
    try:
        if not folder.is_dir():
            raise OSError("the folder is not there")
        if of != "repository":
            path = path.resolve()
        # By a link, the file of another place would be changed.
        elif path.parent.resolve() != folder.resolve() / path.parent.name:
            raise OSError("its folder .claude is a link to another place")
        data = files.read(path, _MAX_BYTES)
        value = _value(data)
    except FileNotFoundError:
        pass
    except OSError as exc:
        why = f"it cannot be read: {exc.strerror or exc}"
    except UnicodeDecodeError:
        why = "it is not UTF-8"
    except (ValueError, RecursionError) as exc:
        # The parser's own message quotes nothing of the file.
        why = f"it has a mistake: {exc}"
    return Settings(of, path, data, {} if why else value, why)


def _value(data: bytes) -> dict[str, Any]:
    """Returns what a file says.

    Raises:
        ValueError: it is not JSON as the harness reads it, or says its permissions in
            another way.
    """
    text = data.decode("utf-8-sig")
    value = json.loads(text, object_pairs_hook=_once, parse_constant=_no_constant)
    if not isinstance(value, dict):
        raise ValueError("it is not an object")
    permissions = value.get("permissions", {})
    if not isinstance(permissions, dict):
        raise ValueError("permissions is not an object")
    for name in LISTS:
        rules = permissions.get(name, [])
        if not isinstance(rules, list) or not all(isinstance(x, str) for x in rules):
            raise ValueError(f"{name} is not a list of texts")
    if permissions.get("defaultMode", MODES[0]) not in MODES:
        raise ValueError("its defaultMode is not one that Cela knows")
    if permissions.get("disableBypassPermissionsMode", "disable") != "disable":
        raise ValueError("disableBypassPermissionsMode can only be disable")
    more = permissions.get("additionalDirectories", [])
    if not isinstance(more, list) or not all(isinstance(x, str) for x in more):
        raise ValueError("additionalDirectories is not a list of texts")
    return value


def _once(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    if len({key for key, _ in pairs}) != len(pairs):
        raise ValueError("a key is there twice, and only the last one counts")
    return dict(pairs)


def _no_constant(_: str) -> None:
    raise ValueError("it has a number that JSON does not")


def _new(folders: Folders, folder: Path, named: list[Path]) -> Path:
    """Looks that a folder can be one of the repositories."""
    if not folder.is_absolute() or not folder.is_dir():
        raise AgentError("write the whole path of the repository's folder")
    real = folder.resolve()
    if real == _home(folders).resolve():
        raise AgentError(
            "that is your own folder, whose settings are yours and of every repository"
        )
    if real in [each.resolve() for each in named]:
        raise AgentError("that repository is there already")
    return folder


def _home(folders: Folders) -> Path:
    return folders.root.parent
