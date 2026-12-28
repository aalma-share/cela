"""The launcher that is a program: what PowerShell gives it arrives as it was typed."""

import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from base import VERSION, files, launcher, update
from base.folders import Folders


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class TheProgram(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        # A folder of a name such as some people have.
        self.program = Path(tmp.name).resolve() / "Zoë Müller & co" / "program"
        self.program.mkdir(parents=True)
        self.place = self.program / "cela.exe"

    def make(self, runs: str) -> bool:
        with mock.patch.object(launcher, "_RUNS", runs):
            return launcher.make(self.program, Path(sys.executable))

    def test_every_argument_arrives_whole_with_the_status_and_the_input(self) -> None:
        said = "import sys\nif sys.argv[1:] == ['--version']:\n"
        said += f"    print('{VERSION}')\n    sys.exit()\n"
        said += "print(ascii([sys.argv[1:], sys.stdin.read()]))\nsys.exit(7)\n"
        self.assertTrue(self.make(said))
        for given in (
            "a&whoami",
            "[?a==`1`] | [0]",
            "100%PATH%",
            "x^y<z>",
            "été",
            "a b",
        ):
            for shell in ("powershell", "cmd"):
                quote = "'" if shell == "powershell" else '"'
                line = f"{quote}{self.place}{quote} {quote}{given}{quote}"
                if shell == "powershell":
                    asked = [shell, "-NoProfile", "-Command"]
                    asked.append(f"& {line}; exit $LASTEXITCODE")
                elif "%" in given:
                    continue
                else:
                    asked = f'cmd /d /s /c "{line}"'
                with self.subTest(given, shell=shell):
                    ran = subprocess.run(asked, input=b"in", capture_output=True)
                    self.assertEqual(ran.returncode, 7, ran.stderr)
                    self.assertEqual(
                        ran.stdout.decode().strip().replace("\\r\\n", ""),
                        ascii([[given], "in"]),
                    )

    def test_one_that_runs_is_replaced(self) -> None:
        waits = f"import sys\nprint('{VERSION}', flush=True)\n"
        waits += "len(sys.argv) > 1 or sys.stdin.read()\n"
        self.assertTrue(self.make(waits))
        with subprocess.Popen(
            self.place, stdin=subprocess.PIPE, stdout=subprocess.PIPE
        ) as old:
            old.stdout.readline()
            self.assertTrue(self.make(f"print('{VERSION}')\n# another"))
            self.assertIn(b"# another", _inside(self.place))
            old.stdin.close()
        self.assertTrue(self.make(waits))
        self.assertEqual([x.name for x in self.program.iterdir()], ["cela.exe"])

    def test_one_that_another_program_holds_is_said_and_not_left_in_front(self) -> None:
        self.assertTrue(self.make(f"print('{VERSION}')\n"))
        self.program.joinpath("in-use").write_text("0.9.0", encoding="ascii")
        here = Folders(self.program.parent)
        # Python opens a file so that it may be read and written, and not moved.
        with (
            open(self.place, "rb"),
            mock.patch.object(files, "_MOVE_TRIES", 2),
            self.assertRaisesRegex(update.UpdateError, "has cela.exe open"),
        ):
            update._take_launcher(here)
        taken = update._take_launcher(here)
        self.assertFalse(self.place.exists())
        launcher.give_back(self.program, taken)
        self.assertTrue(self.place.exists())

    def test_one_that_does_not_run_is_not_left(self) -> None:
        self.assertTrue(self.make(f"print('{VERSION}')\n"))
        self.assertFalse(self.make("raise SystemExit(1)\n"))
        self.assertFalse(self.place.exists())


def _inside(place: Path) -> bytes:
    with zipfile.ZipFile(place) as packed:
        return packed.read("__main__.py")


if __name__ == "__main__":
    unittest.main()
