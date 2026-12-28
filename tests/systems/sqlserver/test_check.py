"""SQL Server takes one read, of its own server: the cases say which."""

import json
import unittest
from pathlib import Path

from base.errors import RefusedError
from systems.sqlserver import check

CASES = json.loads(Path(__file__).with_name("cases.json").read_text(encoding="utf-8"))
SETTINGS = {
    "server": "sql.example.com",
    "database": "dw",
    "user": None,
    "encryption": None,
    "linked_servers": ["listedlink", "listed-link"],
}


def asked(sql: str | None, *args: str) -> check.Read:
    return check.read({"args": list(args), "file": sql}, SETTINGS)


class Statements(unittest.TestCase):
    def test_what_only_reads_goes_through_as_it_was_written(self) -> None:
        # A case has what runs too, when it is written another way.
        for label, sql, *runs in CASES["let_through"]:
            with self.subTest(label):
                read = asked(sql)
                self.assertEqual(
                    check.check({"args": [], "file": sql}, SETTINGS), "read"
                )
                if read.procedure is None:
                    self.assertEqual(read.sql, *(runs or [sql]))

    def test_the_rest_is_refused_with_a_reason(self) -> None:
        for label, sql in CASES["refused"]:
            with self.subTest(label), self.assertRaises(RefusedError) as caught:
                asked(sql)
            self.assertTrue(str(caught.exception))

    def test_one_that_is_not_in_a_file_is_refused_and_told_where_it_goes(self) -> None:
        self.assertEqual(asked("SELECT 1\r\n").sql, "SELECT 1\r\n")
        with self.assertRaisesRegex(RefusedError, "goes in a file, with --file"):
            asked(None, "SELECT 1")

    def test_it_takes_one_statement_and_how_many_rows(self) -> None:
        self.assertEqual(asked("SELECT 1").rows, 200)
        self.assertEqual(asked("SELECT 1", "--rows", "5000").rows, 5000)
        self.assertEqual(asked("SELECT 1", "--rows", "1").rows, 1)
        for sql, *args in (
            (None,),
            (" ",),
            ("SELECT 1", "SELECT 2"),
            ("SELECT 1", "--rows"),
            ("SELECT 1", "--rows", "0"),
            ("SELECT 1", "--rows", "x"),
        ):
            with self.subTest(sql, args=args), self.assertRaises(RefusedError):
                asked(sql, *args)
        with self.assertRaisesRegex(RefusedError, "up to 5000: filter, count or group"):
            asked("SELECT 1", "--rows", "5001")

    def test_a_procedure_is_the_one_of_the_server(self) -> None:
        calls = {
            "sp_help 'dbo.t'": "EXEC sys.sp_help 'dbo.t'",
            "EXEC other..sp_helptext 'dbo.p' ;": "EXEC other.sys.sp_helptext 'dbo.p'",
            "execute [my db].dbo.sp_HelpIndex [t]": (
                "EXEC [my db].sys.sp_helpindex N't'"
            ),
            "EXEC dbo.sp_who": "EXEC sys.sp_who ",
            # As a bare word it would be another statement.
            "EXEC sp_who SHUTDOWN": "EXEC sys.sp_who N'SHUTDOWN'",
            "EXEC [sys].[sp_who] @loginame = [it's]": (
                "EXEC sys.sp_who @loginame = N'it''s'"
            ),
            "sp_columns t, NULL, @column_name='a, b'": (
                "EXEC sys.sp_columns N't', NULL, @column_name = 'a, b'"
            ),
            "sp_spaceused 'dbo.t', @oneresultset = 1": (
                "EXEC sys.sp_spaceused 'dbo.t', @oneresultset = 1"
            ),
        }
        for sql, sent in calls.items():
            with self.subTest(sql):
                self.assertEqual(asked(sql).sql, sent)

    def test_a_refusal_says_how_to_write_it(self) -> None:
        says = {
            "SELECT enable FROM dbo.t": "write it as [enable]",
            "SELECT ж FROM dbo.t": "goes as [name]",
            "SELECT id FROM other.db.dbo.t": "only the owner adds one",
            "SELECT * FROM sys.sql_logins": "sys.server_principals",
        }
        for sql, part in says.items():
            with self.subTest(sql), self.assertRaises(RefusedError) as caught:
                asked(sql)
            self.assertIn(part, str(caught.exception))


class Settings(unittest.TestCase):
    def test_a_server_is_only_its_name(self) -> None:
        for server in (
            "sql",
            "sql.example.com,1433",
            r"sql.example.com\DW",
            "10.0.0.5",
        ):
            with self.subTest(server):
                check.check_settings(SETTINGS | {"server": server})
        odd = ("", "sql;Encrypt=no", "sql ", r"\\host\pipe\sql", "tcp:sql", "sql,x")
        for server in (*odd, "sql\n", "(localdb)\\x", "sql}"):
            with self.subTest(server), self.assertRaises(ValueError):
                check.check_settings(SETTINGS | {"server": server})

    def test_no_name_adds_to_what_the_driver_is_told(self) -> None:
        check.check_settings(SETTINGS | {"database": "My DW-2", "user": "reader.dw"})
        for key in ("database", "user"):
            for odd in ("a;b", "{a}", "a=b", "a\nb", "a'b"):
                with self.subTest(odd), self.assertRaises(ValueError):
                    check.check_settings(SETTINGS | {key: odd})

    def test_its_password_is_of_the_server_and_the_login(self) -> None:
        self.assertIsNone(check.login(SETTINGS))
        self.assertEqual(
            check.login(SETTINGS | {"user": "reader"}),
            ("sqlserver/sql.example.com/reader", "reader"),
        )


if __name__ == "__main__":
    unittest.main()
