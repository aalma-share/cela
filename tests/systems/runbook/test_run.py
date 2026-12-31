"""What runs is the copy of what was approved, and nothing else."""

import contextlib
import json
import subprocess
import sys
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from base import limit
from base.systems import Outcome
from systems.runbook import run
from tests.machine import Machine, is_gone
from tests.systems.runbook.a_runbook import make, settings


class ARun(Machine):
    def setUp(self) -> None:
        super().setUp()
        (self.tmp / "files").mkdir()
        self.enterContext(contextlib.chdir(self.tmp / "files"))

    def ask(self, file: Path, *args: str, **other: Any) -> Outcome:
        request = {"args": list(args), "alone": str(self.tmp / "alone")}
        return run.run(request, settings(file) | other, ["RUN"])

    def says(self, script: str, **more: Any) -> Outcome:
        return self.ask(make(self.tmp, script, **more))

    def test_it_has_its_files_and_its_options_and_nothing_else(self) -> None:
        ended = self.ask(make(self.tmp), "--feeds", "orders", "returns")
        self.assertEqual((ended.outcome, ended.why), ("done", None))
        said, letters, _ = ended.text.split("\n")
        said = json.loads(said)
        self.assertEqual(said["args"], ["--feeds", "orders", "returns"])
        self.assertEqual((said["sql"], said["far"]), ("SELECT 1\n", "far"))
        there = [x for x in said["there"] if x != "__pycache__"]
        self.assertEqual(there, ["beside.py", "rebuild.py", "runbook.toml", "sql"])
        self.assertEqual(said["cela"], [])
        self.assertEqual((said["input"], letters), ("", "the letters: ñ €"))

    def test_what_ran_is_the_whole_line_and_has_no_token(self) -> None:
        token = "eyJ0eXAiOiJKV1QifQ000.invented.token"
        ended = self.says(f"print('it is {token},')")
        self.assertEqual(ended.text, "it is ***,\n")
        for before in ("_", "%20", "\\\\n", "x."):
            said = self.says(f"print('{before}{token}.four.five')").text
            self.assertNotIn("invented", said)
            self.assertNotIn("five", said)
        self.assertNotIn(token, str(ended))
        plain = "surveyJobs.csv dbo.KeyJoin.id SurveyJourney eyJ"
        self.assertEqual(self.says(f"print('{plain}')").text, f"{plain}\n")
        signed = "https://x.example.com/a?sv=1&sig=aB%2Fc&se=2"
        self.assertNotIn("aB", self.says(f"print('{signed}')").text)
        [ran] = ended.ran
        command = subprocess.list2cmdline([sys.executable, "rebuild.py"])
        self.assertEqual((ran["command"], ran["exit"]), (command, 0))

    def test_what_does_not_fit_is_cut_and_it_says_so(self) -> None:
        with mock.patch.object(run, "MAX_BYTES", 100):
            ended = self.says("print('x' * 1000)")
        self.assertEqual(ended.outcome, "done")
        self.assertIn("only the beginning", ended.why)
        self.assertRegex(ended.text, "^x{40,100}$")
        with mock.patch.object(run, "MAX_BYTES", 100):
            ended = self.says("print('x' * 1000); raise SystemExit(3)")
        self.assertEqual(ended.outcome, "failed")
        self.assertIn("code 3", ended.why)
        self.assertIn("only the beginning", ended.why)

    def test_one_that_goes_wrong_says_what_it_said_and_that_it_may_be_half_done(
        self,
    ) -> None:
        ended = self.says("import sys\nprint('one')\nsys.exit('no such table')")
        self.assertEqual(ended.outcome, "failed")
        self.assertIn("the code 1. What it had done until then stays", ended.why)
        self.assertEqual(ended.text, "one\nno such table\n")

    def test_one_that_does_not_end_is_stopped_with_all_that_it_started(self) -> None:
        script = (
            "import subprocess, sys, time\n"
            "code = 'import time; time.sleep(60)'\n"
            "other = subprocess.Popen([sys.executable, '-c', code])\n"
            "print(other.pid, flush=True)\n"
            "time.sleep(60)\n"
        )
        began = time.monotonic()
        with mock.patch.object(limit, "left", return_value=2):
            ended = self.says(script)
        self.assertLess(time.monotonic() - began, 15)
        self.assertEqual(ended.outcome, "may have been applied")
        self.assertIn("did not end in its time", ended.why)
        self.assertTrue(is_gone(int(ended.text)))
        self.assertNotIn("exit", ended.ran[-1])

    def test_it_runs_once_at_a_time(self) -> None:
        file = make(self.tmp, "print('ran')")
        with run._alone(self.tmp / "alone", file):
            ended = self.ask(file)
        self.assertEqual(ended.outcome, "refused")
        self.assertIn("it is running now", ended.why)
        self.assertEqual(ended.ran, [])
        self.assertEqual(self.ask(file).text, "ran\n")

    @unittest.skipIf(sys.platform == "win32", "a link needs an administrator there")
    def test_by_another_way_to_its_folder_it_is_the_same_one(self) -> None:
        file = make(self.tmp, "print('ran')")
        (self.tmp / "other").symlink_to(file.parent)
        with run._alone(self.tmp / "alone", file):
            ended = self.ask(self.tmp / "other" / file.name)
        self.assertIn("it is running now", ended.why)

    def test_changed_after_the_look_of_the_command_it_does_not_run(self) -> None:
        file = make(self.tmp, "print('ran')")
        approved = settings(file)["approved"]
        make(self.tmp, "print('other')")
        ended = self.ask(file, approved=approved)
        self.assertEqual((ended.outcome, ended.ran), ("refused", []))
        self.assertIn("one of its files changed", ended.why)
        self.assertFalse(Path("runbook").exists())

    def test_its_test_runs_nothing_of_it(self) -> None:
        file = make(self.tmp, "print('ran')")
        ended = run.test(settings(file))
        self.assertEqual(ended.outcome, "done")
        self.assertIn("Nothing of it was run", ended.text)
        self.assertEqual(ended.ran, [])
        self.assertFalse(Path("runbook").exists())
        self.assertEqual(run.test(settings(file, False)).outcome, "failed")


if __name__ == "__main__":
    unittest.main()
