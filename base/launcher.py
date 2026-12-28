"""Makes `cela.exe`, what PowerShell and cmd run when they are given `cela`.

With `cela.cmd` alone, Windows' cmd reads what is typed after it: an `&` or a `|` inside
quotes would run another program, which Cela would neither see nor write down.
"""

import contextlib
import subprocess
import tempfile
from pathlib import Path

from base import VERSION, files
from base.processes import no_window

_SECONDS = 60
_RUNS = "import runpy\nrunpy.run_module('base', run_name='__main__', alter_sys=True)\n"
# One that is replaced while it runs. It is deleted the next time.
_LEFT = ".cela-exe-"


def make(program: Path, python: Path) -> bool:
    """Puts a new one in place of the one there is, for the version of that Python.

    It is the one that pip puts beside a package's commands, made by pip itself.

    Returns:
        Whether it is there and runs. When it could not be made, or the machine does not
        let it run, there is none, and `cela.cmd` is found in its place.
    """
    place = program / "cela.exe"
    try:
        clear(program)
        with tempfile.TemporaryDirectory(dir=program, prefix=_LEFT) as made:
            _make(Path(made), python)
            files.move_away(Path(made, "cela.exe"), place)
        asked = [str(place), "--version"]
        said = subprocess.run(
            asked, capture_output=True, timeout=_SECONDS, check=False, **no_window()
        )
        if said.stdout.strip() == VERSION.encode("ascii"):
            return True
    except (OSError, subprocess.SubprocessError, ImportError, ValueError):
        pass
    with contextlib.suppress(OSError):
        clear(program)
    return False


def clear(program: Path) -> None:
    """Takes the one there is away, and what others left.

    Raises:
        OSError: it could not be moved.
    """
    for left in program.glob(f"{_LEFT}*"):
        with contextlib.suppress(OSError):
            files.remove_folder(left) if left.is_dir() else left.unlink()
    if taken := take(program):
        with contextlib.suppress(OSError):
            taken.unlink()


def take(program: Path) -> Path | None:
    """Moves the one there is aside, and returns where. Windows moves one that runs.

    Raises:
        OSError: it could not be moved.
    """
    place = program / "cela.exe"
    if not place.exists():
        return None
    with tempfile.NamedTemporaryFile(dir=program, prefix=_LEFT) as free:
        name = Path(free.name)
    files.move_away(place, name)
    return name


def give_back(program: Path, taken: Path | None) -> None:
    """Puts the one that was moved aside where it was."""
    if taken:
        with contextlib.suppress(OSError):
            files.move_away(taken, program / "cela.exe")


def _make(folder: Path, python: Path) -> None:
    # Of the pip that is in the version's own folder, and only there.
    from pip._vendor.distlib.scripts import ScriptMaker

    maker = ScriptMaker(None, str(folder))
    maker.executable, maker.variants = str(python), {""}
    maker.script_template = _RUNS
    maker.make("cela = base:base", options={"interpreter_args": ["-I"]})
