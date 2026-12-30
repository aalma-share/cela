"""Is the `run` of Host check, in the process that runs a request.

Its host says what it does, so a test can have one that hangs, dies or answers at will.
What ran is left in a file beside `temp`, one line each time: what it did, and the
number of its process.
"""

import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from base import limit
from base.ran import noted
from base.systems import Outcome

# In the place of the code that starts the real one.
START = (
    "import sys; sys.path.insert(0, sys.argv[1]);"
    " import tests.stand_in_system as it; sys.modules['systems.host.run'] = it;"
    " sys.modules['systems.azuresql.run'] = it;"
    " from base.apart import main; main(sys.argv[2])"
)


def run(request: dict[str, Any], settings: dict[str, Any], verdict: object) -> Outcome:
    """Does what the first label of the host asked for says."""
    del settings, verdict
    does = request["args"][0].split(".")[0]
    # It runs in temp/run/<id>/files.
    left = Path.cwd().parents[3]
    with open(left / "ran", "a", encoding="utf-8") as ran:
        ran.write(f"{does} {os.getpid()}\n")
    if does == "hangs":
        time.sleep(300)
    if does == "starts-another":
        code = "import time; time.sleep(300)"
        other = subprocess.Popen([sys.executable, "-c", code])
        (left / "other").write_text(str(other.pid), encoding="utf-8")
        time.sleep(300)
    if does == "slow":
        time.sleep(2)
    if does == "stops-by-itself":
        time.sleep(limit.left(0))
        return Outcome("failed", "the server stopped it")
    if does == "dies":
        os._exit(3)
    if does in ("fails", "calls"):
        return _calls(does)
    if does == "prints":
        print("noise" * 1000)
        os.write(1, b"more noise")
    if does == "brings-too-much":
        return Outcome("done", text="x" * 2_000_000)
    if does == "environment":
        return Outcome("done", text="\n".join(sorted(os.environ)))
    return Outcome("done", text=f"{does} answered")


def _calls(does: str) -> Outcome:
    with noted("a call"):
        if does == "fails":
            raise KeyError("a secret")
    return Outcome("done", ran=[{"command": "a program", "exit": 0}])


def find(within: str) -> Outcome:
    """Looks for what there is until it is stopped."""
    del within
    return run({"args": ["hangs"], "file": None}, {}, "read")


def test(settings: dict[str, Any]) -> Outcome:
    """Answers for the first host on the list."""
    request = {"args": [settings["hosts"][0]], "file": None}
    return run(request, settings, "read")
