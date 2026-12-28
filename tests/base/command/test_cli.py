"""The command: what may be run, from where, and how each thing ends."""

import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from base import VERSION, folders
from base.command import cli
from base.errors import CelaError
from base.folders import Folders
from base.request import MAX_REQUEST_BYTES


class TheCommand(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        here = mock.patch.object(
            folders, "here", return_value=Folders(self.tmp / "cela")
        )
        here.start()
        self.addCleanup(here.stop)

    def cela(self, *args: str) -> tuple[int, str, str]:
        out, errors = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(errors):
            status = cli.main(list(args))
        return status, out.getvalue(), errors.getvalue()

    def test_called_wrongly_it_says_how_it_is_used(self) -> None:
        for args in ([], ["sql"], ["page", "now"], ["back", "now"], ["sign-in"]):
            with self.subTest(args):
                status, out, errors = self.cela(*args)
                self.assertEqual((status, out), (2, ""))
                self.assertIn("usage: cela <command>", errors)
        self.assertFalse((self.tmp / "cela").exists())

    def test_what_an_earlier_version_had_is_not_there(self) -> None:
        for command in ("worker", "configure", "copy-secret", "result", "update"):
            status, _, errors = self.cela(command)
            self.assertEqual(status, 2)
            self.assertIn(f"cela has no command {command}", errors)

    def test_it_says_its_version(self) -> None:
        self.assertEqual(self.cela("--version"), (0, f"{VERSION}\n", ""))

    def test_a_password_is_asked_in_a_terminal_which_the_agent_has_not(self) -> None:
        # Windows says that NUL is a terminal, so the input alone does not tell.
        for input_is_one in (False, True):
            given = io.StringIO("x\n")
            given.isatty = lambda said=input_is_one: said
            with (
                self.subTest(input_is_one=input_is_one),
                mock.patch.object(cli.sys, "stdin", given),
            ):
                status, _, errors = self.cela("sign-in", "dw-dev")
                self.assertEqual(status, 1)
                self.assertIn("is for the owner, in a terminal", errors)

    def test_an_input_that_the_shell_closed_is_told(self) -> None:
        with mock.patch.object(cli.sys, "stdin", None):
            status, _, errors = self.cela("ask", "dw-dev", "--file", "-")
        self.assertEqual(status, 1)
        self.assertIn("the standard input is closed", errors)

    def test_an_input_that_is_not_a_terminal_is_refused_by_itself(self) -> None:
        screen = io.StringIO()
        screen.isatty = lambda: True
        with (
            mock.patch.object(cli.sys, "stdin", io.StringIO("x\n")),
            mock.patch.object(cli.sys, "stdout", screen),
            self.assertRaisesRegex(CelaError, "in a terminal"),
        ):
            cli._only_for_the_owner("sign-in")

    def test_a_password_is_kept_for_the_server_and_the_login(self) -> None:
        here = Folders(self.tmp / "cela")
        here.connections.mkdir(parents=True)
        said = 'environment = "dev"\nserver = "sql.example.com"\ndatabase = "dw"\n'
        one, other = (f'[[connection]]\nname = "{x}"\n{said}' for x in ("a", "b"))
        path = here.connections / "sqlserver.toml"
        path.write_text(f'{one}user = "reader"\n\n{other}', encoding="utf-8")
        with (
            mock.patch.object(cli, "_only_for_the_owner"),
            mock.patch.object(cli.getpass, "getpass", return_value="s3cret") as asks,
            mock.patch.object(cli.passwords, "keep") as keeps,
        ):
            status, out, errors = self.cela("sign-in", "a")
            self.assertEqual((status, errors), (0, ""))
            self.assertNotIn("s3cret", out)
            of = "sqlserver/sql.example.com/reader"
            keeps.assert_called_once_with(of, "reader", "s3cret")
            asks.return_value = ""
            self.assertEqual(self.cela("sign-in", "a")[0], 1)
            self.assertIn("needs no password", self.cela("sign-in", "b")[1])
            self.assertEqual(self.cela("sign-in", "c")[0], 1)
            keeps.assert_called_once()

    def test_what_nothing_foresaw_ends_in_one_line_that_quotes_nothing(self) -> None:
        with mock.patch.object(cli, "carry", side_effect=KeyError("a secret")):
            status, out, errors = self.cela("list")
        self.assertEqual((status, out), (1, ""))
        self.assertIn("unexpected KeyError", errors)
        self.assertNotIn("a secret", errors)
        with mock.patch.object(cli, "carry", side_effect=KeyboardInterrupt):
            self.assertEqual(self.cela("list")[0], 130)


class WhatIsAsked(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.file = self.tmp / "query.sql"
        here = mock.patch.object(
            folders, "here", return_value=Folders(self.tmp / "cela")
        )
        here.start()
        self.addCleanup(here.stop)

    def test_what_follows_the_name_goes_as_it_was_written(self) -> None:
        asked = cli._request("ask", ["app", "--copy", "--branch", "one"])
        self.assertEqual(asked.connection, "app")
        self.assertEqual(asked.args, ("--copy", "--branch", "one"))
        self.assertIsNone(asked.file)
        self.assertEqual(cli._request("list", ["db2"]).args, ("db2",))

    def test_the_file_goes_as_text_whatever_its_editor_saved(self) -> None:
        said = "SELECT 'é'\r\n"
        for encoding in ("utf-8", "utf-8-sig", "utf-16"):
            self.file.write_bytes(said.encode(encoding))
            with self.subTest(encoding):
                args = ["dw-prod", "x", "--file", str(self.file), "y"]
                asked = cli._request("ask", args)
                self.assertEqual(asked.file, said)
                self.assertEqual(asked.args, ("x", "y"))

    def test_a_file_that_cannot_go_is_refused_before_anything_is_asked(self) -> None:
        for data in (b"\xff\x00\xff", b"x" * (MAX_REQUEST_BYTES + 1)):
            self.file.write_bytes(data)
            with self.assertRaises(CelaError):
                cli._request("ask", ["dw-prod", "--file", str(self.file)])
        self.file.unlink()
        with self.assertRaises(CelaError):
            cli._request("ask", ["dw-prod", "--file", str(self.file)])

    def test_a_file_that_is_not_a_question_is_not_even_opened(self) -> None:
        own = self.tmp / "cela"
        own.mkdir()
        (own / "x.sql").write_text("SELECT 1", encoding="utf-8")
        link = self.tmp / "q.sql"
        for path, why in (
            *((x, "a secret") for x in (".env", ".git-credentials", ".ssh/x", "a.pem")),
            *((f"{self.tmp}/{x}", "a secret") for x in (".ENV", ".aws/credentials")),
            (str(own / "x.sql"), "own folder"),
            (str(own / ".." / "cela" / "x.sql"), "own folder"),
            *((x, "another machine") for x in ("//host/s/q.sql", "\\\\host\\s\\q")),
            *(
                (x, "another machine")
                for x in ("\\??\\UNC\\h\\s", "/??/UNC/h/s", "\\.\\??\\UNC\\h")
            ),
        ):
            with self.subTest(path), self.assertRaisesRegex(CelaError, why):
                cli._request("ask", ["dw-prod", "--file", path])
        with contextlib.suppress(OSError):
            link.symlink_to(own / "x.sql")
            with self.assertRaisesRegex(CelaError, "own folder"):
                cli._request("ask", ["dw-prod", "--file", str(link)])

    def test_what_is_not_utf_8_is_refused_before_it_is_asked(self) -> None:
        for args in (["dw-prod", "caf\udce9"], ["dw-prod", "x", "\udce9"]):
            with self.assertRaisesRegex(CelaError, "not UTF-8"):
                cli._request("ask", args)

    def test_its_time_is_taken_off_what_is_asked(self) -> None:
        asked = cli._request("ask", ["dw", "--seconds", "300", "x"])
        self.assertEqual((asked.args, asked.seconds), (("x",), 300))
        self.assertIsNone(cli._request("ask", ["dw", "x"]).seconds)

    def test_with_no_name_or_no_path_it_was_called_wrongly(self) -> None:
        odd = [["dw", "--seconds", x] for x in ("", "0", "-1", "1.5", "x", "9" * 7)]
        for args in ([], ["--file", "x"], ["a b"], ["dw-prod", "--file"], *odd):
            with self.subTest(args), self.assertRaises(cli.UsageError):
                cli._request("ask", args)


if __name__ == "__main__":
    unittest.main()
