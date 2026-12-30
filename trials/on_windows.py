"""Tries on the Windows test machine what is staged here, or what is published.

    git add -A && python trials/on_windows.py
    python trials/on_windows.py published

The first runs every test there, with each of its Pythons, and at the same time goes
from the published version to this one with the install line, and to a next one with
`cela update`. The second is for after a push: it only runs the line of the README. How
the machine is reached is in private/test-machine.toml, which git does not see and
CLAUDE.md describes.
"""

import re
import subprocess
import sys
import tarfile
import tempfile
import tomllib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# A version is never installed over another with its number, so the trial has its own:
# one for the line, and the next for `cela update`.
_NUMBER, _NEXT = "999.0.0", "999.0.1"
_ADDRESS = "http://127.0.0.1:18761"


class Account:
    """One account of the test machine."""

    def __init__(self, options: list[str], at: str) -> None:
        self.options, self.at = options, at

    def give(self, path: Path) -> None:
        """Leaves a file in the user's folder."""
        copy = ["scp", "-q", *self.options, str(path), f"{self.at}:{path.name}"]
        subprocess.run(copy, check=True)

    def unpack(self, path: Path, folder: str) -> None:
        """Leaves what a tar has in a new folder of the user's."""
        self.give(path)
        done = self.run(
            f"(if exist {folder} rmdir /s /q {folder}) && mkdir {folder}"
            f" && tar -xf {path.name} -C {folder} && del {path.name}"
        )
        if done.returncode:
            raise SystemExit(f"{self.at} did not unpack it: {done.stdout}")

    def run(self, command: str) -> subprocess.CompletedProcess[str]:
        """Runs a command of cmd there."""
        return subprocess.run(
            ["ssh", *self.options, self.at, command],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            encoding="utf-8",
            errors="replace",
        )


def main(is_published: bool) -> int:
    """Runs it all, says what each part said, and returns how the program ends."""
    path = ROOT / "private" / "test-machine.toml"
    said = tomllib.loads(path.read_text(encoding="utf-8"))
    tests = Account(said["options"], said["tests"]["at"])
    install = Account(said["options"], said["install"]["at"])
    line = f"{said['install']['python']} install.py"
    install.give(ROOT / "trials" / "install.py")
    commands = [(install, line)]
    if not is_published:
        with tempfile.TemporaryDirectory() as folder:
            tree, site = Path(folder, "cela-tree.tar"), Path(folder, "cela-site.tar")
            staged = _git(ROOT, "write-tree")
            _git(ROOT, "archive", "--format=tar", "-o", str(tree), staged)
            _package(Path(folder, "clone"), staged, site)
            tests.unpack(tree, "cela-tree")
            install.unpack(site, "cela-site")
        commands = [(install, f"{line} cela-site")]
        for python in said["tests"]["pythons"]:
            suite = rf"{said['tests']['run']} {python} cela-tree\trials\suite.py 4"
            commands.append((tests, suite))
    with ThreadPoolExecutor() as pool:
        ended = list(pool.map(lambda x: x[0].run(x[1]), commands))
    for run in ended:
        print(run.stdout)
    return 1 if any(run.returncode for run in ended) else 0


def _package(clone: Path, staged: str, site: Path) -> None:
    """Packages what is staged, with the numbers of the trial and its own address."""
    _git(ROOT, "clone", "-q", "--shared", str(ROOT), str(clone))
    _git(clone, "read-tree", "-u", "--reset", staged)
    says = clone / "base" / "__init__.py"
    package = [sys.executable, "install/package.py", _ADDRESS]
    with tarfile.open(site, "w") as tar:
        tar.add(clone / "CHANGES.md", "CHANGES.md")
        for number, folder in ((_NUMBER, "install"), (_NEXT, "next")):
            line = f'VERSION = "{number}"'
            says.write_text(re.sub(r'(?m)^VERSION = ".*"$', line, says.read_text()))
            _git(clone, "add", "-A")
            subprocess.run(package, cwd=clone, check=True)
            tar.add(clone / "install", folder)


def _git(folder: Path, *args: str) -> str:
    ran = subprocess.run(
        ["git", "-C", str(folder), *args], check=True, stdout=subprocess.PIPE
    )
    return ran.stdout.decode("utf-8").strip()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:] == ["published"]))
