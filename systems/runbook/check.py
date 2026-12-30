"""Whether a runbook is the one that the owner approved, and what it is asked with."""

import hashlib
import json
import os
import re
import subprocess
from pathlib import PurePosixPath, PureWindowsPath
from typing import Any

from base.errors import RefusedError
from base.text import safe
from systems.runbook.definition import DefinitionError, Option, Runbook, load

# The one thing that it does, as its catalogue calls it. Approving it allows it.
RUN = "RUN"
_FINGERPRINT = re.compile(r"[0-9a-f]{64}")


def check_settings(settings: dict[str, Any]) -> None:
    """Checks a connection's own settings, as its file has them.

    Raises:
        ValueError: what is wrong with them.
    """
    file, approved = settings["file"], settings.get("approved")
    whole = PureWindowsPath(file).is_absolute() or PurePosixPath(file).is_absolute()
    if not whole or not file.lower().endswith(".toml"):
        raise ValueError("file is the whole path of the runbook's .toml")
    if approved is not None and not _FINGERPRINT.fullmatch(str(approved)):
        raise ValueError("approved is what the page writes there, and nobody else")


def check(request: dict[str, Any], settings: dict[str, Any]) -> list[str]:
    """Returns what a request does: it runs, which is a change for all Cela knows.

    Raises:
        RefusedError: it is not the one that was approved, or is asked otherwise.
    """
    asked(request, settings)
    return [RUN]


def asked(request: dict[str, Any], settings: dict[str, Any]) -> Runbook:
    """Returns the runbook that a request may run.

    Raises:
        RefusedError: it is not the one that was approved, or is asked otherwise.
    """
    runbook = approved(settings)
    _check_options(runbook.options, request["args"])
    return runbook


def approved(settings: dict[str, Any]) -> Runbook:
    """Returns a runbook, once it is the one that the owner approved.

    Raises:
        RefusedError: it is not, or it cannot be read.
    """
    if settings.get("approved") is None:
        raise RefusedError("the owner has not approved it yet, in the page")
    try:
        runbook = load(settings["file"])
    except DefinitionError as exc:
        raise RefusedError(f"it is not as the owner approved it: {exc}") from None
    if _approval(runbook, settings) != settings["approved"]:
        raise RefusedError(
            "it is not as the owner approved it: one of its files changed since, or the"
            " database that it works with. It runs again once they look at it and"
            " approve it, in the page"
        )
    return runbook


def _approval(runbook: Runbook, settings: dict[str, Any]) -> str:
    """Returns what is approved: the runbook as it is, where it works.

    Raises:
        RefusedError: the connection that it works with is not there.
    """
    uses = settings["uses"]
    if isinstance(uses, str):
        raise RefusedError(f"the connection that it works with, {uses}, is not there")
    parts = [runbook.fingerprint, uses["server"], uses["database"]]
    return hashlib.sha256(json.dumps(parts).encode("ascii")).hexdigest()


def terms(settings: dict[str, Any]) -> tuple[str, int]:
    """Returns how a runbook is asked, and how many seconds it may take.

    Raises:
        RefusedError: it cannot be asked.
    """
    runbook = approved(settings)
    return " ".join(map(_shown, runbook.options.values())), runbook.seconds


def shown(settings: dict[str, Any]) -> dict[str, Any]:
    """Returns all that a runbook is, for the owner to read before they approve it.

    With what is wrong with it, when it cannot be read, and then with no fingerprint.
    """
    try:
        runbook = load(settings["file"])
        approval = _approval(runbook, settings)
    except (DefinitionError, RefusedError) as exc:
        return {"fingerprint": None, "why": safe(str(exc))}
    folder = runbook.path.parent
    return {
        "fingerprint": approval,
        "why": None,
        "approved": approval == settings.get("approved"),
        "where": f"{settings['uses']['database']}, in {settings['uses']['server']}",
        "folder": str(folder),
        "command": safe(subprocess.list2cmdline([runbook.program, *runbook.words])),
        "options": [safe(_shown(option)) for option in runbook.options.values()],
        "seconds": runbook.seconds,
        "files": [
            {
                "name": safe(os.path.relpath(path, folder)),
                "text": safe(data.decode("utf-8", "replace").replace("\r\n", "\n")),
            }
            for path, data in runbook.contents.items()
        ],
    }


def _shown(option: Option) -> str:
    if option.takes is None:
        return f"[{option.name}]"
    most = f", up to {option.most}" if option.most > 1 else ""
    return f"[{option.name} <{option.takes.pattern}>{most}]"


def _check_options(options: dict[str, Option], args: list[str]) -> None:
    """Checks that there is nothing but options of its own, with values that fit.

    Raises:
        RefusedError: there is something else.
    """
    given: dict[str, list[str]] = {}
    for word in args:
        if word.startswith("--"):
            if word not in options:
                its = ", ".join(options) or "none"
                raise RefusedError(f"{word} is not one of its options: {its}")
            if word in given:
                raise RefusedError(f"{word} is there twice")
            now = given[word] = []
        elif not given:
            raise RefusedError(f"{word} is of no option")
        else:
            now.append(word)
    for name, values in given.items():
        _check_values(options[name], values)


def _check_values(option: Option, values: list[str]) -> None:
    """Checks what is given to one option.

    Raises:
        RefusedError: it is not what the option takes.
    """
    if option.takes is None:
        if values:
            raise RefusedError(f"{option.name} takes no value")
        return
    if not values:
        raise RefusedError(f"{option.name} has no value")
    if len(values) > option.most:
        raise RefusedError(f"{option.name} takes {option.most} at most")
    for value in values:
        if not option.takes.fullmatch(value) or not value.isprintable():
            raise RefusedError(
                f"{value} is not what {option.name} takes: {option.takes.pattern}"
            )
