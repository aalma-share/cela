r"""Tries the install line on Windows, in an account that is only for trials.

    python install.py [<folder of a version that is not published>]

It DELETES the folder `cela` of the account, so it runs only where somebody left a file
`only-for-trials` in the user's folder. First it runs the line of the README over the
version there is, and then with no Cela at all. With a folder, which has `install`,
`next` and `CHANGES.md`, it goes on from the published version to that of `install`: it
updates, finds that a file was changed, puts it back, returns and updates again. From
there `cela update` goes to that of `next`. It ends on the published version, which is
what the next update begins from.
"""

import functools
import hashlib
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import winreg
from pathlib import Path

HOME = Path.home()
CELA = HOME / "cela"
PROGRAM = CELA / "program"
PAGE_SAID = HOME / "page-said.json"
PUBLISHED = "https://raw.githubusercontent.com/aalma-share/cela/main"
PORT = 18761
POWERSHELL = r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"
CONNECTION = """[[connection]]
name = "work"
organization = "contoso"
signs_in_as = "reader@example.com"
"""


class Trial:
    """What is looked at, and how much of it was not well."""

    def __init__(self) -> None:
        self.bad = 0

    def ok(self, what: str, is_well: bool, said: object = "") -> None:
        """Says how one thing went, and what was said when it is not well."""
        self.bad += not is_well
        print("ok  " if is_well else "BAD ", what, "" if is_well else said, flush=True)


def main(folder: Path | None) -> int:
    """Tries what is published, then the version of a folder. Returns how it ends."""
    if not (HOME / "only-for-trials").is_file():
        print(f"{HOME} is not of an account for trials: nothing was done")
        return 2
    trial = Trial()
    published(trial)
    if folder:
        not_published(trial, folder)
    print("all well" if not trial.bad else f"{trial.bad} BAD")
    return 1 if trial.bad else 0


def published(trial: Trial) -> None:
    """The line of the README, over the version there is and on a clean account."""
    if (PROGRAM / "in-use").exists():
        before = in_use()
        said = line(PUBLISHED)
        trial.ok(f"the line, over {before}: {in_use()}", "is in use" in said, said)
    take_away()
    said = line(PUBLISHED)
    trial.ok(f"the line, with no Cela: {in_use()}", "is in use" in said, said)
    page = json.loads(PAGE_SAID.read_text(encoding="utf-8"))
    is_well = page["version"] == in_use() and not page["newer"]["found"]
    trial.ok("it opened the page, which knows of no newer one", is_well, page["newer"])
    code, said = cela("list")
    trial.ok("it answers", code == 0 and "no connection yet" in said, said)


def not_published(trial: Trial, folder: Path) -> None:
    """From the published version to that of a folder, and back."""
    handler = functools.partial(Quiet, directory=str(folder))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    address = f"http://127.0.0.1:{PORT}"
    before = in_use()
    connections = CELA / "config" / "connections"
    connections.mkdir(parents=True, exist_ok=True)
    (connections / "devops.toml").write_text(CONNECTION, encoding="utf-8")
    # One that is refused is written down too, and reaches nothing.
    cela("ask", "work", "boards", "work-item", "delete", "--id", "1")
    kept = owned()
    trial.ok("there is activity to keep", any("activity" in x for x in kept), kept)

    said = line(address)
    new = in_use()
    trial.ok(f"the line, from {before} to {new}", new != before, said)
    trial.ok("config and logs are as they were", owned() == kept)
    code, said = cela("list")
    trial.ok("the connection is there", code == 0 and "work" in said, said)

    check = PROGRAM / new / "systems" / "devops" / "check.py"
    check.write_text(check.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    # When it was last well, so that it does not wait for an hour to look.
    (CELA / "temp" / "looked").unlink(missing_ok=True)
    code, said = cela("list")
    is_refused = code != 0 and "not as they were published" in said
    trial.ok("with a file that was changed it runs nothing", is_refused, said)
    said = line(address)
    is_back = "putting them back" in said and cela("list")[0] == 0
    trial.ok("the line puts it back", is_back, said)

    code, said = cela("back")
    is_back = in_use() == before and cela("list")[0] == 0
    trial.ok(f"cela back returns to {before}", is_back, said)
    said = line(address)
    trial.ok(f"and the line brings {new} again", in_use() == new, said)
    updated(trial, folder)
    said = line(PUBLISHED)
    trial.ok(f"it ends on {before}", in_use() == before, said)
    (connections / "devops.toml").unlink()


def updated(trial: Trial, folder: Path) -> None:
    """From one version to the next with `cela update`."""
    old = in_use()
    code, said = cela("update")
    trial.ok("cela update finds none newer", code == 0 and "none newer" in said, said)

    site = folder / "install"
    shutil.copytree(folder / "next", site, dirs_exist_ok=True)
    [packed] = site.glob("cela-*1.zip")
    whole = packed.read_bytes()
    packed.write_bytes(whole[: len(whole) // 2])
    code, said = cela("update")
    is_kept = code != 0 and "nothing was installed" in said and in_use() == old
    trial.ok("cut halfway, it installs nothing", is_kept, said)

    packed.write_bytes(whole)
    kept = owned()
    # As it is under PowerShell 7, whose modules the one that installs cannot load.
    code, said = cela("update", PSModulePath=r"C:\Program Files\PowerShell\7\Modules")
    new = in_use()
    is_well = code == 0 and new != old and cela("--version") == (0, new)
    trial.ok(f"cela update goes from {old} to {new}", is_well, said)
    trial.ok("config and logs are as they were too", owned() == kept)
    cela("back")
    trial.ok(f"and cela back returns to {old}", in_use() == old)


class Quiet(http.server.SimpleHTTPRequestHandler):
    """Gives the files of a folder, and writes nothing of it."""

    def log_message(self, *_: object) -> None:
        """Says nothing."""


def line(address: str) -> str:
    """Runs the install line as if it was pasted, and returns what it said."""
    # By the standard input: Defender stops a PowerShell that has it as an argument.
    pasted = f"irm {address}/install/get.ps1 | iex\n"
    ran = subprocess.run(
        [POWERSHELL, "-NoProfile", "-Command", "-"],
        input=pasted.encode("ascii"),
        env=environment(),
        cwd=HOME,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=300,
    )
    return ran.stdout.decode("utf-8", "replace").strip()


def cela(*args: str, **more: str) -> tuple[int, str]:
    """Runs one command of Cela, and returns its status and what it said."""
    ran = subprocess.run(
        [PROGRAM / "cela.exe", *args],
        env=environment() | more,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=300,
    )
    return ran.returncode, ran.stdout.decode("utf-8", "replace").strip()


def environment() -> dict[str, str]:
    """Returns that of the account, with this Python and a stand-in of the browser."""
    path = [x for x in os.environ["PATH"].split(";") if Path(x) != PROGRAM]
    browser = f"{sys.executable} {Path(__file__).resolve()} --page %s &"
    return os.environ | {
        "PATH": ";".join(path),
        "CELA_PYTHON": sys.executable,
        "BROWSER": browser.replace("\\", "/"),
    }


def look_at(page: str) -> None:
    """Stands in for the browser: keeps what the page says, and closes it."""
    with urllib.request.urlopen(f"{page}live", timeout=20):
        for _ in range(100):
            with urllib.request.urlopen(f"{page}state", timeout=20) as answer:
                state = json.load(answer)
            if state["newer"]["looked"]:
                break
            time.sleep(0.2)
        PAGE_SAID.write_text(json.dumps(state), encoding="utf-8")


def in_use() -> str:
    """Returns the version that the launcher runs."""
    return (PROGRAM / "in-use").read_text(encoding="ascii").strip()


def owned() -> dict[str, str]:
    """Returns what tells each file of the owner from any other."""
    return {
        str(path.relative_to(CELA)): hashlib.sha256(path.read_bytes()).hexdigest()
        for name in ("config", "logs")
        for path in (CELA / name).rglob("*")
        if path.is_file()
    }


def take_away() -> None:
    """Leaves the account as one that never had Cela."""
    if CELA.exists():
        shutil.rmtree(CELA)
    access = winreg.KEY_READ | winreg.KEY_WRITE
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, access) as key:
        path, kind = winreg.QueryValueEx(key, "Path")
        rest = [x for x in path.split(";") if not re.search(r"\\cela\\program\\?$", x)]
        winreg.SetValueEx(key, "Path", 0, kind, ";".join(rest))


if __name__ == "__main__":
    if sys.argv[1:2] == ["--page"]:
        look_at(sys.argv[2])
    else:
        sys.exit(main(Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else None))
