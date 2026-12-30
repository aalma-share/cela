"""What a runbook is: its own file, and each file that it names, read once.

The fingerprint is of what was read, and what was read is what runs. So nothing that
changes on the disk in between has any effect.
"""

import hashlib
import os
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from base import files
from base.names import secret_file

# Each of its files is shown in the page, for the owner to read before they approve it.
_MOST_BYTES = 1024 * 1024
_KEYS = {"run", "files", "seconds", "option"}
_OPTION_KEYS = {"name", "takes", "most"}
_NAME = re.compile(r"--[a-z][a-z0-9-]*", re.ASCII)
# The command `cela ask` takes these for itself.
_OF_CELA = {"--file", "--seconds"}


class DefinitionError(Exception):
    """A runbook cannot be read, or says something that it may not."""


@dataclass(frozen=True)
class Option:
    """One option that whoever asks may give.

    Attributes:
        takes: what each of its values has to be, whole, as a regular expression. None
            for an option with no value.
        most: how many values it takes at most.
    """

    name: str
    takes: re.Pattern[str] | None
    most: int


@dataclass(frozen=True)
class Runbook:
    """One runbook, as it was read.

    Attributes:
        path: its own file.
        program: what starts it, by its whole path. It runs where it is.
        words: what follows the program, before the options.
        contents: what each of its files has, by its whole path, its own among them.
        fingerprint: what tells all of this from any other.
    """

    path: Path
    program: Path
    words: tuple[str, ...]
    contents: dict[Path, bytes]
    options: dict[str, Option]
    seconds: int
    fingerprint: str

    def copy_to(self, folder: Path) -> Path:
        """Writes its files, and no other, as they are among themselves.

        Returns:
            Where its own file is in the copy, which is where it runs.
        """
        top = Path(os.path.commonpath([path.parent for path in self.contents]))
        for path, data in self.contents.items():
            to = folder / path.relative_to(top)
            to.parent.mkdir(parents=True, exist_ok=True)
            to.write_bytes(data)
        return folder / self.path.parent.relative_to(top)


def load(file: str) -> Runbook:
    """Reads a runbook, with all of its files.

    Raises:
        DefinitionError: what is wrong with it.
    """
    path = Path(os.path.normpath(file))
    data = _read(path)
    try:
        raw = tomllib.loads(data.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        raise DefinitionError(f"{path.name} is not TOML, or not UTF-8") from None
    if unknown := sorted(set(raw) - _KEYS):
        raise DefinitionError(f"{path.name}: {unknown[0]} is not one of its keys")
    run, named = _texts(raw, "run"), _texts(raw, "files")
    seconds = raw.get("seconds")
    if type(seconds) is not int or not 1 <= seconds <= 3600:
        raise DefinitionError("seconds is a number, between 1 and 3600")
    program = _program(path.parent, run[0])
    contents = {path: data}
    for name in named:
        if Path(name).is_absolute():
            raise DefinitionError(f"{name} is not written from the runbook's folder")
        if secret_file(name):
            raise DefinitionError(f"the name of {name} says that it holds a secret")
        each = Path(os.path.normpath(path.parent / name))
        contents[each] = _read(each)
    for word in run[1:]:
        # It would run as it is then, and not as it was when the owner looked at it.
        each = Path(os.path.normpath(path.parent / word))
        if each not in contents and each.is_file():
            raise DefinitionError(f"run names {word}, which is not one of its files")
    try:
        os.path.commonpath(contents)
    except ValueError:
        raise DefinitionError("its files are not all in the same disk") from None
    return Runbook(
        path,
        program,
        tuple(run[1:]),
        contents,
        _options(raw.get("option", [])),
        seconds,
        _fingerprint(path, program, contents),
    )


def _fingerprint(path: Path, program: Path, contents: dict[Path, bytes]) -> str:
    each = [("program", _read(program.resolve(), None))]
    # From its own folder, so that the disk it is in does not count.
    each += [
        (Path(os.path.relpath(one, path.parent)).as_posix(), data)
        for one, data in contents.items()
    ]
    lines = (f"{hashlib.sha256(data).hexdigest()} {name}\n" for name, data in each)
    return hashlib.sha256("".join(sorted(lines)).encode("utf-8")).hexdigest()


def _program(folder: Path, given: str) -> Path:
    if not re.search(r"[/\\]", given):
        raise DefinitionError(
            f"{given} is not a path: the first thing of run is the program with its"
            " whole path, or with its path from the runbook's folder"
        )
    program = Path(os.path.normpath(folder / given))
    # Windows gives one to cmd, which reads what follows again: `&` starts another.
    if program.suffix.lower() in (".bat", ".cmd"):
        raise DefinitionError(f"{program.name} is a batch file, which is not run")
    return program


def _options(raw: Any) -> dict[str, Option]:
    if not isinstance(raw, list) or not all(isinstance(each, dict) for each in raw):
        raise DefinitionError("each option is a [[option]]")
    found: dict[str, Option] = {}
    for each in raw:
        name, takes, most = each.get("name"), each.get("takes"), each.get("most", 1)
        if not isinstance(name, str) or not _NAME.fullmatch(name):
            raise DefinitionError("the name of an option is as --from-date")
        if name in _OF_CELA:
            raise DefinitionError(f"{name} is an option of cela ask: call it otherwise")
        if name in found:
            raise DefinitionError(f"{name} is there twice")
        if unknown := sorted(set(each) - _OPTION_KEYS):
            raise DefinitionError(f"{name}: {unknown[0]} is not one of its keys")
        if type(most) is not int or most < 1:
            raise DefinitionError(f"{name}: most is how many values it takes")
        try:
            pattern = None if takes is None else re.compile(takes, re.ASCII)
        except (re.error, TypeError):
            why = "takes is not a regular expression"
            raise DefinitionError(f"{name}: {why}") from None
        found[name] = Option(name, pattern, most)
    return found


def _texts(raw: dict[str, Any], key: str) -> list[str]:
    given = raw.get(key)
    if not isinstance(given, list) or not given:
        raise DefinitionError(f"{key} is needed: a list of texts")
    if not all(isinstance(x, str) and x and x.isprintable() for x in given):
        raise DefinitionError(f"{key} is a list of texts, each of one line")
    return given


def _read(path: Path, limit: int | None = _MOST_BYTES) -> bytes:
    try:
        return files.read(path, limit)
    except OSError as exc:
        why = exc.strerror or exc
        raise DefinitionError(f"{path} cannot be read: {why}") from None
