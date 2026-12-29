"""The machine of a test: a `cela` folder of its own, in the system's temp folder."""

import contextlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest import mock

from base import VERSION, folders, integrity
from base.activity import answer_file
from base.folders import Folders
from base.request import Answer, read_answer

WEB_CHECK = """[[connection]]
name = "web-check"
about = "Where the drivers come from"
hosts = ["pypi.org", "*.example.com"]
"""
CLOUD = """[[connection]]
name = "cloud-dev"
environment = "dev"
subscription = "11111111-1111-1111-1111-111111111111"
signs_in_as = "reader@example.com"
"""


class Machine(unittest.TestCase):
    """A machine with Cela, set up by hand, where nothing was asked."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.here = Folders(self.tmp / "cela")
        self.here.config.mkdir(parents=True)

    def connect(self, text: str = WEB_CHECK, kind: str = "host") -> None:
        """Writes the file of a type's connections, as the owner would by hand."""
        self.here.connections.mkdir(exist_ok=True)
        path = self.here.connections / f"{kind}.toml"
        path.write_text(text, encoding="utf-8")

    def install(self) -> Path:
        """Has this code be of an install, with two files, and returns its folder."""
        own = self.here.program / VERSION
        for name in ("README.md", "systems/check.py"):
            (own / name).parent.mkdir(parents=True, exist_ok=True)
            (own / name).write_text("as published", encoding="utf-8")
        said = {"files": integrity._of_all(own)}
        (own / "published").write_text(json.dumps(said), encoding="utf-8")
        self.enterContext(mock.patch.object(folders, "PROGRAM", own))
        return own

    def lines(self, request_id: str | None = None) -> list[dict[str, Any]]:
        """Returns the activity's lines, of one request or of all."""
        found = [
            json.loads(line)
            for path in sorted(self.here.activity.glob("*.jsonl"))
            for line in path.read_text(encoding="utf-8").splitlines()
        ]
        return [x for x in found if request_id is None or x["id"] == request_id]

    def steps(self, request_id: str | None = None) -> list[str]:
        return [line["step"] for line in self.lines(request_id)]

    def ran(self) -> list[str]:
        """Returns what the stand-in of a system did, with its process."""
        path = self.here.root / "ran"
        return path.read_text(encoding="utf-8").splitlines() if path.exists() else []

    def answer(self, request_id: str) -> Answer:
        return read_answer(answer_file(self.here, request_id).read_bytes())

    def left(self) -> list[str]:
        """Returns the requests that have a folder still."""
        there = self.here.running
        return sorted(x.name for x in there.iterdir()) if there.exists() else []

    def all_are_old(self) -> Any:
        """Has what was cut now be settled now, and not in a minute."""
        return mock.patch("base.running._YOUNG", timedelta(0))

    def start(self, *args: str, **settings: object) -> subprocess.Popen:
        """Starts `cela` as a process of its own."""
        given = {"root": str(self.here.root), "stand_in_system": True} | settings
        environment = {**os.environ, "PYTHONPATH": str(folders.PROGRAM)}
        return subprocess.Popen(
            [sys.executable, "-m", "tests.stand_in", json.dumps(given), *args],
            cwd=folders.PROGRAM,
            env=environment,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

    def cela(
        self, *args: str, given: bytes = b"", **settings: object
    ) -> tuple[int, str, str]:
        """Runs `cela` to its end, and returns its status and what it printed."""
        return self.ended(self.start(*args, **settings), given)

    def ended(
        self, process: subprocess.Popen, given: bytes = b""
    ) -> tuple[int, str, str]:
        """Waits for a `cela` to end, and returns its status and what it printed."""
        with contextlib.closing(process.stdout), contextlib.closing(process.stderr):
            out, errors = process.communicate(given, timeout=60)
        said = (each.decode("utf-8").replace("\r\n", "\n") for each in (out, errors))
        return process.returncode, *said


def now() -> datetime:
    return datetime.now(UTC)


def is_gone(number: int) -> bool:
    """Whether a process is no longer there, soon."""
    for _ in range(100):
        if sys.platform == "win32":
            said = subprocess.run(
                ["tasklist", "/NH", "/FI", f"PID eq {number}"],
                capture_output=True,
                check=False,
            ).stdout
            if not re.search(rb"\b%d\b" % number, said):
                return True
        else:
            try:
                os.kill(number, 0)
            except ProcessLookupError:
                return True
        time.sleep(0.05)
    return False
