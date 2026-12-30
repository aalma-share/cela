"""The drivers: the library of its maker that a type of system is reached with.

Cela arrives with none. Each is installed by the owner's click in a folder of its own,
from PyPI, with the fingerprint of every file in Cela's code. A request runs with its
driver's own Python, which has none of the program's libraries. What a driver needs
that is no package of Python comes from its maker's own address.
"""

import functools
import hashlib
import http.client
import json
import os
import shutil
import subprocess
import sys
import tomllib
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

from base import files
from base.errors import CelaError
from base.folders import PROGRAM, Folders
from base.processes import StepError, clean_environment, run_told
from base.ran import noted
from base.trust import trusted

# Where each one is described: the folder of the type that brings it.
_DESCRIBED = PROGRAM / "systems"
# What says that a folder is whole, and the Python that made it.
_MARK = "installed"
_PACKAGES = "pypi.org"
_INDEX = f"https://{_PACKAGES}/simple"
# A network may be slow, and the largest has 85 MB.
_INSTALL_SECONDS = 15 * 60
_ANSWERS_SECONDS = 60


class DriverError(CelaError):
    """A driver could not be installed. It goes on counting as missing."""


@dataclass(frozen=True)
class File:
    """A file that a driver needs and is no package of Python.

    Attributes:
        name: what it is called in the driver's folder.
        address: where its maker has it.
        unpacked: whether it is a zip with one folder, which takes that name.
    """

    name: str
    address: str
    sha256: str
    unpacked: bool = False

    @property
    def host(self) -> str:
        """Who has it."""
        return self.address.split("/")[2]


@dataclass(frozen=True)
class Driver:
    """One driver, at the exact version that was reviewed.

    Attributes:
        id: the folder of `systems/` that describes it.
        module: what Python loads, to see that it works.
        size: how much is downloaded, for the owner.
        page: the maker's page that names it.
        listed: every package it needs, with the fingerprint of each file.
        besides: what else it needs.
    """

    id: str
    name: str
    version: str
    maker: str
    licence: str
    module: str
    size: str
    page: str
    listed: Path
    besides: tuple[File, ...] = ()

    @property
    def hosts(self) -> list[str]:
        """Who it comes from, for the owner to accept."""
        return [_PACKAGES, *(file.host for file in self.besides)]

    def folder(self, here: Folders) -> Path:
        """Returns where it goes. Another list of files is another folder."""
        mark = hashlib.sha256(_text(self.listed))
        for file in self.besides:
            mark.update(file.sha256.encode("ascii"))
        return here.drivers / self.name / f"{self.version}-{mark.hexdigest()[:8]}"

    def python(self, here: Folders) -> Path:
        """Returns the Python that has it."""
        inside = ("Scripts", "python.exe")
        if sys.platform != "win32":
            inside = ("bin", "python")
        return self.folder(here).joinpath(".venv", *inside)

    def is_installed(self, here: Folders) -> bool:
        """Whether all of it is there, and made by the Python that Cela runs with."""
        try:
            return files.read(self.folder(here) / _MARK, 4096) == _mark()
        except OSError:
            return False


@functools.cache
def driver(kind: str) -> Driver:
    """Returns the driver that the folder of a type describes."""
    described = _DESCRIBED / kind / "driver.toml"
    raw = tomllib.loads(described.read_text(encoding="utf-8"))
    besides = tuple(File(**file) for file in raw.pop("file", []))
    listed = described.with_name("requirements.txt")
    return Driver(id=kind, listed=listed, besides=besides, **raw)


def install(here: Folders, it: Driver, temp: Path) -> None:
    """Installs a driver, in the place of what was left there of it.

    Args:
        here: this machine's `cela` folder.
        it: the driver.
        temp: where what is brought goes meanwhile.

    Raises:
        DriverError: it could not be. It counts as missing.
        OSError: its folder could not be used.
    """
    folder, python = it.folder(here), it.python(here)
    # First its mark, so that one half deleted is never taken for whole.
    (folder / _MARK).unlink(missing_ok=True)
    files.remove_folder(folder)
    files.private_folder(folder)
    environment = clean_environment(temp) | {"PIP_CONFIG_FILE": os.devnull}
    own = [sys.executable, "-I", "-m"]

    def step(command: list[str]) -> None:
        said: list[str] = []
        try:
            with noted(subprocess.list2cmdline(command)):
                run_told(command, folder, environment, said.append, _INSTALL_SECONDS)
        except StepError as exc:
            # pip says what is wrong first, and the details after it.
            wrong = next((x for x in said if x.startswith("ERROR: ")), str(exc))
            raise DriverError(wrong.removeprefix("ERROR: ")) from None

    step([*own, "venv", "--without-pip", str(folder / ".venv")])
    step(
        [
            *(*own, "pip", "--python", str(python), "install", "--isolated"),
            *("--index-url", _INDEX, "--require-hashes", "--only-binary", ":all:"),
            *("--no-deps", "--no-cache-dir", "--no-input"),
            *("--disable-pip-version-check", "-r", str(it.listed)),
        ]
    )
    for file in it.besides:
        _bring(file, folder, temp)
    try:
        step([str(python), "-I", "-c", f"import {it.module}"])
    except DriverError as exc:
        raise DriverError(f"it was brought, and it does not load: {exc}") from None
    files.write_new(folder / _MARK, _mark())


def _bring(file: File, folder: Path, temp: Path) -> None:
    """Brings a file from its maker, and leaves it in a driver's folder.

    Raises:
        DriverError: it did not come, or it is not the one that was reviewed.
        OSError: a folder could not be used.
    """
    here, host = temp / "brought", file.host
    try:
        with (
            noted(f"GET {file.address}"),
            urllib.request.urlopen(
                file.address, timeout=_ANSWERS_SECONDS, context=trusted()
            ) as came,
            here.open("wb") as kept,
        ):
            shutil.copyfileobj(came, kept)
            size = int(came.headers["Content-Length"] or 0)
            if kept.tell() < size:
                raise DriverError(
                    f"{file.name} did not come whole from {host}: {kept.tell()} bytes"
                    f" of {size}"
                )
    except (OSError, http.client.HTTPException) as exc:
        raise DriverError(f"{file.name} did not come from {host}: {exc}") from None
    with here.open("rb") as brought:
        if hashlib.file_digest(brought, "sha256").hexdigest() != file.sha256:
            raise DriverError(f"{file.name}, as {host} has it, is not the reviewed one")
    if not file.unpacked:
        shutil.move(here, folder / file.name)
        return
    with zipfile.ZipFile(here) as packed:
        for one in packed.infolist():
            one.filename = one.filename.partition("/")[2]
            if one.filename:
                packed.extract(one, folder / file.name)
    here.unlink()


def _mark() -> bytes:
    """Returns what tells the Python that Cela runs with: a driver is made for it."""
    made_by = {"version": list(sys.version_info[:2]), "in": sys.base_prefix}
    return json.dumps(made_by).encode("ascii")


def _text(path: Path) -> bytes:
    # The same on a machine whose git ends the lines another way.
    return path.read_bytes().replace(b"\r\n", b"\n")
