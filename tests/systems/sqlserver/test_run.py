"""A read of SQL Server saves nothing, and says what it brought or why not."""

import re
import sys
import unittest
from collections.abc import Iterator
from datetime import date, datetime, time
from typing import Any
from unittest import mock

from base import passwords, ran
from base.systems import Outcome
from systems.sql import answer
from tests.systems.sqlserver import stand_in_driver as driver
from tests.systems.sqlserver.test_check import SETTINGS

# The driver is not among the program's own libraries: each has a Python of its own.
with mock.patch.dict(sys.modules, {"mssql_python": driver}):
    from systems.sqlserver import run

WITH_A_LOGIN = SETTINGS | {"user": "reader"}


class Reads(unittest.TestCase):
    def setUp(self) -> None:
        self.session = driver.Session()
        self.enterContext(mock.patch.object(driver, "session", self.session))

    def ask(self, sql: str, *more: str, **settings: Any) -> Outcome:
        asked = {"args": more, "file": sql}
        return run.run(asked, SETTINGS | settings, "read")

    def test_what_ran_is_each_call_as_it_was_with_no_password(self) -> None:
        self.session.brings = {"SELECT 1": [(["n"], [(1,)])]}
        ran.taken()
        with mock.patch.object(passwords, "kept", return_value="pass word"):
            self.ask("SELECT 1", **WITH_A_LOGIN)
        first, *rest = ran.taken()
        self.assertEqual(self.session.given["pwd"], "pass word")
        self.assertEqual(
            first["command"],
            f"mssql_python.connect({self.session.address!r}, autocommit=False,"
            " timeout=15, uid='reader', pwd=***)",
        )
        self.assertEqual([x["command"] for x in rest], self.session.asked)
        self.assertEqual([x["exit"] for x in (first, *rest)], [0, 0, 0])
        # Of the one that went wrong, how the request ended says it.
        self.session.brings = {"SELECT 1": driver.Error("no")}
        self.ask("SELECT 1")
        *_, last = ran.taken()
        self.assertEqual((last["command"], "exit" in last), ("SELECT 1", False))

    def test_a_read_comes_with_its_columns_and_takes_back_what_it_did(self) -> None:
        self.session.brings = {
            "SELECT 1": [(["id", "name"], [(1, "a|b\n"), (2, None)])]
        }
        outcome = self.ask("SELECT 1")
        self.assertEqual(outcome.outcome, "done")
        self.assertEqual(outcome.text, "id | name\n---\n1 | a\\|b\\n\n2 | NULL")
        self.assertEqual(outcome.rows, 2)
        self.assertEqual(self.session.ended, ["cursor", "rollback", "close"])
        self.assertIs(self.session.given["autocommit"], False)

    def test_a_value_that_the_server_cuts_is_one_that_does_not_fit(self) -> None:
        # Else it would be cut with nobody saying it.
        [most] = re.findall(r"TEXTSIZE ([0-9]+)", run._BEGINS)
        self.assertGreater(int(most) // 2, answer.MAX_BYTES)

    def test_the_rest_of_a_table_is_not_read(self) -> None:
        def rows() -> Iterator[Any]:
            yield from ((at,) for at in range(3))
            raise driver.Error("x", "HYT00")

        self.session.brings = {"SELECT 1": [(["id"], rows())]}
        outcome = self.ask("SELECT 1", "--rows", "2")
        self.assertEqual((outcome.outcome, outcome.rows), ("done", 2), outcome.why)
        self.assertIn("only the first 2 rows", outcome.why)

    def test_a_procedure_that_brings_no_table_says_so(self) -> None:
        self.session.brings = {"EXEC sys.sp_helpindex 'dbo.t'": []}
        outcome = self.ask("sp_helpindex 'dbo.t'")
        self.assertEqual(outcome.outcome, "done")
        self.assertIn("brought no table", outcome.why)

    def test_a_procedure_may_bring_several_tables(self) -> None:
        tables = [(["Name"], [("t",)]), (["Column", "Type"], [("id", "int")])]
        self.session.brings = {"EXEC sys.sp_help 'dbo.t'": tables}
        outcome = self.ask("sp_help 'dbo.t'")
        self.assertEqual(outcome.text, "Name\n---\nt\n\nColumn | Type\n---\nid | int")

    def test_the_code_of_a_procedure_comes_as_it_is(self) -> None:
        lines = [(["Text"], [("CREATE PROC p AS\r\n",), ("\tSELECT 1\r\n",)])]
        self.session.brings = {"EXEC sys.sp_helptext 'dbo.p'": lines}
        outcome = self.ask("EXEC sp_helptext 'dbo.p'")
        self.assertEqual(outcome.text, "CREATE PROC p AS\r\n\tSELECT 1\r\n")

    def test_json_comes_in_one_piece(self) -> None:
        name = next(x for x in run._BY_PIECES if x.startswith("JSON"))
        pieces = [([name], [('[{"id":',), ("1}]",)])]
        self.session.brings = {"SELECT 1 AS id FOR JSON PATH": pieces}
        outcome = self.ask("SELECT 1 AS id FOR JSON PATH", "--rows", "1")
        self.assertEqual(outcome.text, '[{"id":1}]')

    def test_a_small_number_has_the_digits_that_it_has_there(self) -> None:
        columns = [("r", float, None, 24, 24, 0, True), "f"]
        rows = [(0.10000000149011612, 0.1), (16777216.0, 1.5), (None, None)]
        rows += [(3.4028234663852886e38, 0), (-103.21731567382812, 0)]
        self.session.brings = {"SELECT 1": [(columns, rows)]}
        lines = self.ask("SELECT 1").text.splitlines()[2:]
        self.assertEqual(lines[:3], ["0.1 | 0.1", "16777216.0 | 1.5", "NULL | NULL"])
        self.assertEqual(lines[3:], ["3.4028235e+38 | 0", "-103.217316 | 0"])

    def test_a_time_that_may_have_lost_a_digit_says_so(self) -> None:
        when = datetime(2026, 1, 2, 3, 4, 5)
        columns = [
            ("seven", datetime, None, 27, 27, 7, True),
            ("three", datetime, None, 23, 23, 3, True),
            ("day", date, None, 10, 10, 0, True),
            ("", time, None, 16, 16, 7, True),
            ("any", str, None, 0, 0, 0, True),
        ]
        row = (when, when, when.date(), when.time(), when)
        self.session.brings = {
            "SELECT 1": [(columns, [row, row])],
            "SELECT 2": [(columns, [(None, when, when.date(), None, "2026")])],
        }
        outcome = self.ask("SELECT 1")
        self.assertIn("a seventh in any, column 4, seven:", outcome.why)
        self.assertIn("2026-01-02 03:04:05", outcome.text)
        why = self.ask("SELECT 1", "--rows", "1").why
        self.assertIn("only the first 1 rows", why)
        self.assertIn("a seventh in any", why)
        self.assertIsNone(self.ask("SELECT 2").why)
        many = [(f"c{at}", *columns[0][1:]) for at in range(9)]
        self.session.brings["SELECT 3"] = [(many, [(when,) * 9])]
        self.assertIn("in c0, c1, c2, c3, c4 and others:", self.ask("SELECT 3").why)

    def test_half_a_character_is_explained(self) -> None:
        def rows() -> Iterator[Any]:
            yield ("a",)
            raise UnicodeDecodeError("utf-16-le", b"\x3d\xd8", 0, 2, "unexpected end")

        self.session.brings = {"SELECT 1": [(["t"], rows())]}
        outcome = self.ask("SELECT 1")
        self.assertEqual(outcome.outcome, "failed")
        self.assertIn("half of a character", outcome.why)

    def test_what_the_server_says_comes_as_the_reason(self) -> None:
        said = "[Microsoft][ODBC Driver 18 for SQL Server][SQL Server]Invalid object"
        self.session.brings = {"SELECT 1": driver.Error(said, "42S02", 208)}
        outcome = self.ask("SELECT 1")
        self.assertEqual(outcome, Outcome("failed", "Invalid object (208)"))
        self.assertEqual(self.session.ended, ["rollback", "close"])

    def test_one_that_takes_too_long_says_so(self) -> None:
        self.session.brings = {"SELECT 1": driver.Error("x", "HYT00")}
        self.assertIn("took too long", self.ask("SELECT 1").why)

    def test_the_encryption_is_the_strictest_that_the_owner_did_not_lower(self) -> None:
        for choice, part in (
            (None, "Encrypt=yes;TrustServerCertificate=no"),
            ("checked", "Encrypt=yes;TrustServerCertificate=no"),
            ("unchecked", "Encrypt=yes;TrustServerCertificate=yes"),
            ("none", "Encrypt=no"),
        ):
            with self.subTest(choice):
                self.ask("SELECT 1", encryption=choice)
                self.assertTrue(self.session.address.endswith(f";{part}"))

    def test_a_certificate_that_is_not_trusted_is_explained(self) -> None:
        said = "[Microsoft]SSL Provider: The certificate chain is not trusted."
        self.session.brings = {"connect": driver.Error(said, "08001")}
        why = self.ask("SELECT 1").why
        self.assertIn("did not prove who it is", why)
        self.assertEqual(self.session.asked, [])

    def test_with_no_login_it_signs_in_with_the_session_of_windows(self) -> None:
        self.ask("SELECT 1")
        self.assertIn("Trusted_Connection=yes", self.session.address)
        self.assertNotIn("pwd", self.session.given)

    def test_the_password_of_a_login_comes_from_where_it_is_kept(self) -> None:
        with mock.patch.object(passwords, "kept", return_value="p;w}d") as kept:
            self.ask("SELECT 1", user="reader")
        kept.assert_called_once_with("sqlserver/sql.example.com/reader")
        self.assertNotIn("Trusted_Connection", self.session.address)
        self.assertNotIn("p;w}d", self.session.address)
        self.assertEqual(self.session.given["pwd"], "p;w}d")

    def test_with_no_password_kept_it_says_who_types_it(self) -> None:
        with mock.patch.object(passwords, "kept", return_value=None):
            outcome = self.ask("SELECT 1", user="reader")
        self.assertEqual(outcome.outcome, "failed")
        self.assertIn("the owner types it once", outcome.why)
        self.assertEqual(self.session.address, "")


class Tests(unittest.TestCase):
    def test_it_says_who_signed_in_and_whether_it_could_write(self) -> None:
        session = driver.Session()
        who = ("DOMAIN\\someone", "NTLM", "Developer Edition", "16.0.1000.6", "dw", 1)
        names = [(f"db{number}",) for number in range(22)]
        session.brings = {
            run._WHO: [(["a"], [who])],
            run._DATABASES: [(["name"], names)],
        }
        with mock.patch.object(driver, "session", session):
            outcome = run.test(SETTINGS)
        self.assertEqual(outcome.outcome, "done")
        self.assertIn("Signed in as DOMAIN\\someone (NTLM)", outcome.text)
        self.assertIn("db19 and 2 more", outcome.text)
        self.assertIn("could also change data", outcome.text)


if __name__ == "__main__":
    unittest.main()
