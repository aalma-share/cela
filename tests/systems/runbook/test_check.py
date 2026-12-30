"""A runbook runs only as it was approved, and only with the options that it has."""

import contextlib
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from base.errors import RefusedError
from systems.runbook import check
from systems.runbook.definition import DefinitionError, load
from tests.systems.runbook.a_runbook import OPTIONS, make, settings

CASES = json.loads(Path(__file__).with_name("cases.json").read_text("utf-8"))


class WithOne(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.file = make(self.tmp)
        self.settings = settings(self.file)

    def refused(self, *args: str, **other: Any) -> str:
        with self.assertRaises(RefusedError) as caught:
            check.check({"args": list(args)}, self.settings | other)
        return str(caught.exception)


class WhatWasApproved(WithOne):
    def test_it_runs_as_it_was_approved_and_that_is_a_change(self) -> None:
        self.assertEqual(check.check({"args": []}, self.settings), ["RUN"])

    def test_without_an_approval_nothing_runs(self) -> None:
        self.assertIn("has not approved it yet", self.refused(approved=None))

    def test_any_change_of_any_file_refuses_it(self) -> None:
        folder = self.file.parent
        names = [
            *("runbook.toml", "rebuild.py", "beside.py", "sql/orders.sql"),
            "../../tools/far.txt",
        ]
        self.assertEqual(len(load(str(self.file)).contents), len(names))
        for name in names:
            path = folder / name
            was = path.read_bytes()
            with self.subTest(name):
                path.write_bytes(was + b" ")
                self.assertIn("one of its files changed", self.refused())
                path.unlink()
                self.assertIn("cannot be read", self.refused())
                path.write_bytes(was)
                self.assertEqual(check.check({"args": []}, self.settings), ["RUN"])

    def test_two_files_that_change_places_refuse_it(self) -> None:
        one, other = self.file.parent / "beside.py", self.file.parent / "rebuild.py"
        texts = one.read_bytes(), other.read_bytes()
        other.write_bytes(texts[0])
        one.write_bytes(texts[1])
        self.assertIn("one of its files changed", self.refused())

    def test_the_program_and_a_file_that_change_places_refuse_it(self) -> None:
        one, other = self.tmp / "one.exe", self.file.parent / "program"
        one.write_bytes(b"one")
        other.write_bytes(b"other")
        self.file = make(self.tmp, run=[str(one)], files=["program"])
        self.settings = settings(self.file)
        one.write_bytes(b"other")
        other.write_bytes(b"one")
        self.assertIn("one of its files changed", self.refused())

    def test_another_program_refuses_it(self) -> None:
        program = self.tmp / "program.exe"
        program.write_bytes(b"one")
        self.file = make(self.tmp, run=[str(program), "rebuild.py"])
        self.settings = settings(self.file)
        self.assertEqual(check.check({"args": []}, self.settings), ["RUN"])
        program.write_bytes(b"other")
        self.assertIn("one of its files changed", self.refused())

    def test_the_same_files_in_another_place_are_the_same(self) -> None:
        with tempfile.TemporaryDirectory() as other:
            there = make(Path(other).resolve())
            self.assertEqual(settings(there)["approved"], self.settings["approved"])

    def test_it_was_approved_for_one_server_and_one_database(self) -> None:
        for key in ("server", "database"):
            uses = self.settings["uses"] | {key: "other"}
            with self.subTest(key):
                self.assertIn("the database that it works", self.refused(uses=uses))
        self.assertIn("dw-prod, is not there", self.refused(uses="dw-prod"))


class WhatItIsAskedWith(WithOne):
    def test_what_fits_goes_through(self) -> None:
        for label, args in CASES["let through"].items():
            with self.subTest(label):
                self.assertEqual(check.check({"args": args}, self.settings), ["RUN"])

    def test_what_does_not_fit_is_refused(self) -> None:
        for label, (args, why) in CASES["refused"].items():
            with self.subTest(label):
                self.assertIn(why, self.refused(*args))

    def test_the_agent_is_told_its_options_and_its_time(self) -> None:
        self.assertEqual(
            check.terms(self.settings),
            (
                "[--feeds <orders|returns>, up to 2]"
                r" [--from-date <\d{4}-\d{2}-\d{2}>] [--dry-run]",
                200,
            ),
        )


class ItsOwnFile(WithOne):
    def wrong(self, text: str) -> str:
        self.file.write_text(text, encoding="utf-8")
        with self.assertRaises(DefinitionError) as caught:
            load(str(self.file))
        return str(caught.exception)

    def test_what_it_may_not_say(self) -> None:
        planted = self.file.parent / "json.py"
        script = self.file.parent / "rebuild.py"
        good = {
            "run": json.dumps([sys.executable, "rebuild.py"]),
            "files": '["rebuild.py"]',
            "seconds": "60",
        }
        for key, value, why in (
            ("run", '["python", "rebuild.py"]', "python is not a path"),
            ("run", '["./not-there.exe"]', "cannot be read"),
            ("run", "[]", "run is needed"),
            ("run", '"x"', "run is needed"),
            ("run", '["./x", "a\\nb"]', "each of one line"),
            ("run", json.dumps([sys.executable, "beside.py"]), "not one of its"),
            ("run", json.dumps([sys.executable, str(planted)]), "a whole path"),
            # Of its files, but not the one of the copy.
            ("run", json.dumps([sys.executable, str(script)]), "a whole path"),
            ("run", json.dumps([sys.executable, str(self.tmp)]), "a whole path"),
            ("run", json.dumps([sys.executable, f"-f{planted}"]), "a whole path"),
            ("run", json.dumps([sys.executable, f"--file={planted}"]), "a whole path"),
            ("run", json.dumps([sys.executable, f"file={planted}"]), "a whole path"),
            ("run", json.dumps([sys.executable, f"-Da.b={planted}"]), "a whole path"),
            ("files", '["not-there.py"]', "cannot be read"),
            ("files", '["sql"]', "cannot be read"),
            ("files", '["../../.env"]', "says that it holds a secret"),
            ("files", json.dumps([str(self.file)]), "from the runbook's folder"),
            ("seconds", "29", "between 30 and 3600"),
            ("seconds", "3601", "between 30 and 3600"),
            ("seconds", "true", "between 30 and 3600"),
            ("shell", "true", "shell is not one of its keys"),
            ("option", "[1]", "each option is a [[option]]"),
        ):
            with self.subTest(key, value=value):
                said = {**good, key: value}
                text = "".join(f"{name} = {it}\n" for name, it in said.items())
                self.assertIn(why, self.wrong(text))
        rest = "".join(f"{name} = {it}\n" for name, it in good.items())
        for option, why in (
            ('name = "feeds"', "is as --from-date"),
            ('name = "--seconds"', "is an option of cela ask"),
            ('name = "--file"', "is an option of cela ask"),
            ('name = "--x"\ntakes = "("', "not a regular expression"),
            ('name = "--x"\ntakes = 1', "not a regular expression"),
            ('name = "--x"\nmost = 0', "how many values"),
            ('name = "--x"\nhelp = "y"', "help is not one of its keys"),
            ('name = "--x"\n[[option]]\nname = "--x"', "--x is there twice"),
        ):
            with self.subTest(option):
                self.assertIn(why, self.wrong(f"{rest}[[option]]\n{option}\n"))
        self.assertIn("is not TOML", self.wrong("run = "))

    def test_on_windows_only_an_exe_is_run(self) -> None:
        with mock.patch.object(sys, "platform", "win32"):
            for name in (
                "go.bat",
                "go.CMD",
                "go.bat.",
                "go.cmd ",
                "go.bat::$DATA",
                "go",
            ):
                with self.subTest(name):
                    text = f'run = ["./{name}"]\nfiles = ["rebuild.py"]\nseconds = 60'
                    self.assertIn("is not an .exe", self.wrong(text))

    def test_what_is_out_of_all_measure_is_its_own_mistake(self) -> None:
        text = self.file.read_text(encoding="utf-8")
        for takes in ("a{99999999999999999999}", "(" * 5000 + ")" * 5000):
            asks = f"{text}\n[[option]]\nname = '--x'\ntakes = '{takes}'\n"
            with self.subTest(takes[:9]):
                self.wrong(asks)
        word = json.dumps([sys.executable, "x" * 5000])
        self.file.write_text(re.sub("(?m)^run = .*", lambda _: f"run = {word}", text))
        # No file has such a name, on any system, so there is nothing wrong with it.
        with contextlib.suppress(DefinitionError):
            load(str(self.file))

    @unittest.skipIf(sys.platform == "win32", "a link needs an administrator there")
    def test_a_link_is_not_followed(self) -> None:
        path = self.file.parent / "beside.py"
        path.rename(self.tmp / "elsewhere.py")
        os.symlink(self.tmp / "elsewhere.py", path)
        with self.assertRaisesRegex(DefinitionError, "is a link"):
            load(str(self.file))


class ItsSettings(unittest.TestCase):
    def test_its_file_is_a_whole_path_and_the_approval_a_fingerprint(self) -> None:
        for file, approved in (
            ("runbook.toml", None),
            (r"C:\repos\etl\rebuild.py", None),
            (r"C:\repos\etl\runbook.toml", "yes"),
        ):
            with self.subTest(file), self.assertRaises(ValueError):
                check.check_settings({"file": file, "approved": approved})


class WhatTheOwnerReads(WithOne):
    def test_it_has_the_whole_of_every_file(self) -> None:
        shown = check.shown(self.settings)
        self.assertTrue(shown["approved"])
        self.assertIsNone(shown["why"])
        texts = {Path(x["name"]).as_posix(): x["text"] for x in shown["files"]}
        self.assertEqual(len(texts), 5)
        self.assertEqual(texts["sql/orders.sql"], "SELECT 1\n")
        self.assertIn(OPTIONS, texts["runbook.toml"])
        self.assertIn("rebuild.py", shown["command"])
        self.assertEqual(shown["seconds"], 200)

    def test_what_hides_in_a_file_is_seen(self) -> None:
        self.file = make(self.tmp, "print(1)  # \u202e hidden\n")
        shown = check.shown(settings(self.file, approved=False))
        self.assertFalse(shown["approved"])
        [text] = [x["text"] for x in shown["files"] if x["name"] == "rebuild.py"]
        self.assertIn("\\u202e", text)

    def test_one_that_cannot_be_read_has_nothing_to_approve(self) -> None:
        self.file.write_text("run = ")
        shown = check.shown(self.settings)
        self.assertIsNone(shown["fingerprint"])
        self.assertIn("is not TOML", shown["why"])


if __name__ == "__main__":
    unittest.main()
