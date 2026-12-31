"""The types of system there are: one folder each under `systems/`.

The command and the page find a type by its name, and know nothing else of it.
"""

import functools
import importlib
import tomllib
from dataclasses import dataclass
from dataclasses import field as default
from pathlib import Path
from types import ModuleType
from typing import Any

from base import drivers
from base.folders import PROGRAM

FOLDER = PROGRAM / "systems"
_LISTS = ("reads", "never", "programs")


@dataclass(frozen=True)
class Outcome:
    """How what a type ran ended, and what it brought.

    Attributes:
        ran: each thing that this machine ran, as it was run and never as it was asked
            for, with its `command`, its `seconds` and its `exit`: the code of a
            program, or 0 for a call to a driver that went well. It is for the activity,
            not for the agent, and has no password. See `base/ran.py`.
        rows: how many it brought, in a type that answers with rows.
        late: whether it ended once the time its type gave it was over.
    """

    outcome: str
    why: str | None = None
    text: str | None = None
    ran: list[dict[str, Any]] = default(default_factory=list)
    rows: int | None = None
    late: bool = False


@dataclass(frozen=True)
class Field:
    """One setting of a type's connections.

    Attributes:
        key: its name in the file.
        label: its name in the page.
        list: whether it holds several texts.
        listed: whether `cela list` tells it to the agent. Never a server or a login.
        optional: whether it may be left out.
        choices: the only values it takes, when they are few. The first is what one left
            out is.
    """

    key: str
    label: str
    example: str = ""
    help: str = ""
    list: bool = False
    listed: bool = False
    optional: bool = False
    choices: tuple[str, ...] = ()


@dataclass(frozen=True)
class System:
    """What a type's catalogue says.

    Attributes:
        id: the type, which names its folder and its connections' file.
        environment: whether its connections have one.
        usage: what follows the connection's name in `cela ask`.
        seconds: how long a request may take at most.
        file: how what is given with --file is read. As `text`, the type takes it whole;
            as `words`, it is what would follow the connection, and as `one`, a single
            word of it.
        reads: what every connection reads, in the owner's words.
        commands: in a type reached by commands, those of each line of `reads`, with the
            options of each. They are in its `reads.toml`.
        exceptions: what may be added to one connection, and what each one lets do.
        never: what no exception allows.
        finds: what this machine already has of this type, for the page to offer when a
            connection is added. Empty in a type whose `run` has no `find`.
        adds: in a type whose commands need one, the option that holds each one to what
            the connection is of. Cela adds it.
        takes: how to read in the page what is written after each command.
        driver: the folder of the type that brings its driver, when it needs one.
        password: what its login's password is called there.
        approves: whether the owner approves in the page what a connection runs, which
            is what allows its exceptions. Its `check` then has `terms` and `shown`,
            and what was approved is in its settings, as `approved`.
        programs: those that reach the same with no Cela, each by the name of its file,
            for the page to block to the agent. Types that share one share them all.
    """

    id: str
    name: str
    group: str
    about: str
    environment: bool
    usage: str
    seconds: int
    reads: tuple[str, ...]
    exceptions: dict[str, str]
    never: tuple[str, ...]
    fields: tuple[Field, ...]
    finds: str = ""
    commands: dict[str, dict[str, str]] = default(default_factory=dict)
    adds: str = ""
    takes: str = ""
    driver: str = ""
    password: str = "password"
    file: str = "text"
    approves: bool = False
    programs: tuple[str, ...] = ()

    def check(self) -> ModuleType:
        """Returns the code that decides for this type."""
        return importlib.import_module(f"systems.{self.id}.check")

    def library(self) -> drivers.Driver | None:
        """Returns the driver that this type is reached with, when it needs one."""
        return drivers.driver(self.driver) if self.driver else None

    def login(self, settings: dict[str, Any]) -> tuple[str, str] | None:
        """Returns whose password a connection needs, and its user, or None."""
        login = getattr(self.check(), "login", None)
        return login(settings) if login else None

    def terms(self, settings: dict[str, Any]) -> tuple[str, int]:
        """Returns how a connection is asked, and the most seconds a request may take.

        Raises:
            RefusedError: what it runs is not what the owner approved.
        """
        if self.approves:
            return self.check().terms(settings)
        return self.usage, self.seconds

    def icon(self) -> Path:
        return FOLDER / self.id / "icon.svg"


@functools.cache
def systems() -> dict[str, System]:
    """Returns every type there is, by its id."""
    found = {}
    for path in sorted(FOLDER.glob("*/catalog.toml")):
        raw: dict[str, Any] = tomllib.loads(path.read_text(encoding="utf-8"))
        if (reads := path.with_name("reads.toml")).is_file():
            raw["commands"] = tomllib.loads(reads.read_text(encoding="utf-8"))
            raw["reads"] = list(raw["commands"])
        fields = tuple(
            Field(**field | {"choices": tuple(field.get("choices", ()))})
            for field in raw.pop("field")
        )
        lists = {name: tuple(raw.pop(name, ())) for name in _LISTS}
        exceptions = raw.pop("exceptions", {})
        kind = path.parent.name
        found[kind] = System(
            id=kind, fields=fields, exceptions=exceptions, **lists, **raw
        )
    return found
