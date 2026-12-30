"""The process that runs a request: what it is given, and that it can be stopped."""

import os
import subprocess
import sys
import time
from typing import Any
from unittest import mock

from base import apart, lock
from base.apart import CrashedError
from base.folders import PROGRAM
from base.request import new_id
from base.running import Run, running, settle
from tests import stand_in_system
from tests.machine import Machine, is_gone, now


def task(does: str) -> dict[str, Any]:
    asked = {"args": [f"{does}.example.com"], "file": None}
    return {"type": "host", "do": "run", "with": [asked, {}, "read"]}


class Apart(Machine):
    def setUp(self) -> None:
        super().setUp()
        self.enterContext(mock.patch.object(apart, "_START", stand_in_system.START))
        self.run_folder = self.enterContext(running(self.here, new_id(now())))

    def run_it(self, does: str, seconds: float = 20, started: Any = None) -> Any:
        ends = time.monotonic() + seconds
        return apart.run(self.run_folder, task(does), ends, started or (lambda: None))

    def is_free(self) -> bool:
        return not lock.is_held(self.run_folder.process_lock)

    def test_it_brings_back_how_it_ended(self) -> None:
        outcome = self.run_it("host")
        self.assertEqual((outcome.outcome, outcome.text), ("done", "host answered"))
        self.assertTrue(self.is_free())

    def test_it_brings_back_what_ran(self) -> None:
        program, call = self.run_it("calls").ran
        self.assertEqual((program["command"], call["command"]), ("a program", "a call"))
        self.assertEqual(call["exit"], 0)

    def test_what_ran_comes_also_when_it_fails(self) -> None:
        failed = self.run_it("fails")
        self.assertEqual(failed.outcome, "failed")
        self.assertEqual([x["command"] for x in failed.ran], ["a call"])
        self.assertNotIn("exit", failed.ran[0])

    def test_nothing_runs_before_it_is_written_down_that_it_starts(self) -> None:
        seen = []

        def started() -> None:
            # It is there, with its lock and its number, and has been given nothing.
            time.sleep(0.2)
            there = self.run_folder.number.exists()
            seen.append((self.ran(), self.is_free(), there))

        self.run_it("host", started=started)
        self.assertEqual(seen, [([], False, True)])
        self.assertEqual(len(self.ran()), 1)

    def test_one_that_cannot_be_written_down_does_not_run(self) -> None:
        with self.assertRaises(ZeroDivisionError):
            self.run_it("host", started=lambda: 1 / 0)
        self.assertEqual(self.ran(), [])
        self.assertTrue(self.is_free())

    def test_past_its_time_it_is_stopped_with_all_it_started(self) -> None:
        began = time.monotonic()
        self.assertIsNone(self.run_it("starts-another", 4))
        # By the end of its time, and not after it.
        self.assertLess(time.monotonic() - began, 4)
        self.assertTrue(self.is_free())
        other = int((self.here.root / "other").read_text(encoding="utf-8"))
        self.assertTrue(is_gone(other))

    def test_one_that_ends_without_an_answer_is_told(self) -> None:
        with self.assertRaisesRegex(CrashedError, "ended before it answered"):
            self.run_it("dies")

    def test_one_that_brings_too_much_is_told(self) -> None:
        with (
            mock.patch.object(apart, "_MAX_BYTES", 1_000_000),
            self.assertRaisesRegex(CrashedError, "bytes of an answer"),
        ):
            self.run_it("brings-too-much")

    def test_a_failure_nothing_foresaw_quotes_nothing(self) -> None:
        outcome = self.run_it("fails")
        self.assertEqual(outcome.outcome, "failed")
        self.assertIn("unexpected KeyError", outcome.why)
        self.assertNotIn("a secret", outcome.why)

    def test_what_a_library_prints_is_not_taken_for_the_answer(self) -> None:
        self.assertEqual(self.run_it("prints").text, "prints answered")

    def test_it_gets_only_what_is_listed_of_the_environment(self) -> None:
        # One of them is a token that Azure DevOps would be read with.
        token = "AZURE_DEVOPS_EXT_PAT"
        more = {token: "x", "PYTHONPATH": "/nowhere", "AWS_SECRET": "x"}
        with mock.patch.dict(os.environ, more):
            names = self.run_it("environment").text.split("\n")
        self.assertFalse(set(more) & set(names))
        self.assertIn("PATH", names)
        self.assertIn("TMPDIR", names)

    def test_given_nothing_it_runs_nothing(self) -> None:
        code = [sys.executable, "-I", "-c", stand_in_system.START]
        for given in (b"", b'{"type": "hos'):
            done = subprocess.run(
                [*code, str(PROGRAM), str(self.run_folder.folder)],
                input=given,
                cwd=self.run_folder.files,
                capture_output=True,
                timeout=30,
                check=False,
            )
            self.run_folder.number.unlink()
            self.assertEqual((done.returncode, done.stdout), (1, b"ready\n"))
        self.assertEqual(self.ran(), [])


class WhatWasLeft(Machine):
    def test_one_that_goes_on_alone_is_stopped_by_who_comes_after(self) -> None:
        # With no small guard between them, as if that one had been stopped too.
        run = Run(self.here.running / new_id(now()))
        run.files.mkdir(parents=True)
        code = [sys.executable, "-I", "-c", "import time; time.sleep(300)"]
        holds = (
            "import sys, time; sys.path.insert(0, sys.argv[1])\n"
            "import os; from pathlib import Path\n"
            "from base import files, lock; from base.running import Run\n"
            "run = Run(Path(sys.argv[2])); held = lock.hold(run.process_lock, '')\n"
            "files.write_new(run.number, b'%d' % os.getpid())\n"
            "print(flush=True); time.sleep(300)\n"
        )
        code = [sys.executable, "-c", holds, str(PROGRAM), str(run.folder)]
        with subprocess.Popen(
            code, stdout=subprocess.PIPE, **apart.own_group()
        ) as process:
            process.stdout.readline()
            with self.all_are_old():
                settle(self.here)
            self.assertNotEqual(process.wait(10), 0)
        self.assertEqual(self.left(), [])


if __name__ == "__main__":
    import unittest

    unittest.main()
