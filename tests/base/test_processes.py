"""What another program is started with, and that it ends with all it started."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from base import folders, processes
from base.lock import hold
from base.processes import StepError, clean_environment, run_told


class Environment(unittest.TestCase):
    def test_it_is_a_list_and_not_what_there_is(self) -> None:
        # MongoDB's driver tells the server of an agent when it sees one of these.
        left_set = dict.fromkeys(
            ("CLAUDECODE", "AI_AGENT", "PYTHONPATH", "PGHOST"), "1"
        )
        folder = Path(tempfile.gettempdir())
        with mock.patch.dict(os.environ, left_set):
            environment = clean_environment(folder)
        self.assertEqual(left_set.keys() & environment.keys(), set())
        self.assertEqual(environment["PATH"], os.environ["PATH"])
        self.assertEqual(environment["TMPDIR"], str(folder))

    def test_what_the_ssh_of_windows_needs_is_there_though_nobody_gave_it(self) -> None:
        folder = Path(tempfile.gettempdir())
        with mock.patch.object(processes.sys, "platform", "win32"):
            for given, found in (
                ({"SYSTEMDRIVE": "D:"}, r"D:\ProgramData"),
                ({"SYSTEMDRIVE": "D:", "PROGRAMDATA": r"E:\Data"}, r"E:\Data"),
            ):
                with mock.patch.dict(os.environ, given, clear=True):
                    environment = clean_environment(folder)
                self.assertEqual(environment["PROGRAMDATA"], found)


class AStep(unittest.TestCase):
    def run_it(self, code: str, say: object = None, seconds: float = 60) -> list[str]:
        said: list[str] = []
        command = [sys.executable, "-I", "-c", code]
        run_told(command, Path.cwd(), dict(os.environ), say or said.append, seconds)
        return said

    def test_one_that_is_given_up_is_stopped_with_all_it_started(self) -> None:
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        lock = Path(tmp.name, "held")
        holds = (
            f"import sys, time; sys.path.insert(0, {str(folders.PROGRAM)!r})\n"
            "from pathlib import Path; from base.lock import hold\n"
            f"held = hold(Path({str(lock)!r}), ''); print('held', flush=True)\n"
            "time.sleep(300)\n"
        )
        starts = (
            f"import subprocess, sys; subprocess.run([sys.executable, '-c', {holds!r}])"
        )
        # As Ctrl+C does, once it is under way; and one that does not end in time.
        with self.assertRaises(KeyboardInterrupt):
            self.run_it(starts, mock.Mock(side_effect=KeyboardInterrupt))
        hold(lock, "it goes on", 10).close()
        with self.assertRaisesRegex(StepError, "did not end in time"):
            self.run_it(starts, seconds=3)
        hold(lock, "it goes on", 10).close()

    def test_one_that_fails_says_the_last_thing_it_said(self) -> None:
        with self.assertRaisesRegex(StepError, "^second$"):
            self.run_it("print('first'); print('second'); raise SystemExit(4)")
        with self.assertRaisesRegex(StepError, "ended with status 4"):
            self.run_it("raise SystemExit(4)")


if __name__ == "__main__":
    unittest.main()
