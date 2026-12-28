"""The command ends with the shell of Git Bash that ran it."""

import os
import subprocess
import sys
import unittest

from base.caller import ASKED_BY
from base.folders import PROGRAM

CODE = (
    "import sys, time; sys.path.insert(0, sys.argv[1])\n"
    "from base.caller import end_with_the_shell\n"
    "end_with_the_shell(); print(flush=True); time.sleep(float(sys.argv[2]))\n"
)


class TheShell(unittest.TestCase):
    def start(self, asked_by: str, seconds: str) -> subprocess.Popen:
        process = subprocess.Popen(
            [sys.executable, "-c", CODE, str(PROGRAM), seconds],
            env={**os.environ, ASKED_BY: asked_by},
            stdout=subprocess.PIPE,
        )
        self.addCleanup(process.stdout.close)
        process.stdout.readline()
        return process

    @unittest.skipUnless(sys.platform == "win32", "only Git Bash on Windows needs it")
    def test_it_ends_as_soon_as_that_shell_is_gone(self) -> None:
        with subprocess.Popen(
            [sys.executable, "-c", "input()"], stdin=subprocess.PIPE
        ) as shell:
            asks = self.start(str(shell.pid), "300")
            self.assertIsNone(asks.poll())
            shell.kill()
        self.assertEqual(asks.wait(10), 1)

    def test_with_no_shell_to_look_at_it_goes_on(self) -> None:
        for asked_by in ("", "x", "999999999"):
            with self.subTest(asked_by):
                self.assertEqual(self.start(asked_by, "0").wait(10), 0)


if __name__ == "__main__":
    unittest.main()
