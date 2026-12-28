"""Oracle takes one read, of its own database: the cases say which."""

import json
import unittest
from pathlib import Path

from base.errors import RefusedError
from systems.oracle import check

CASES = json.loads(Path(__file__).with_name("cases.json").read_text(encoding="utf-8"))
SETTINGS = {
    "server": "dw.example.com",
    "port": None,
    "database": "DWPROD.example.com",
    "user": "reader",
    "encryption": None,
    "database_links": ["sales", "ARCHIVE.EXAMPLE.COM"],
}


def asked(sql: str) -> dict[str, object]:
    return {"args": [], "file": sql}


class Statements(unittest.TestCase):
    def test_what_only_reads_goes_through_as_it_was_written(self) -> None:
        # A case has what runs too, when it is written another way.
        for label, sql, *runs in CASES["let_through"]:
            with self.subTest(label):
                self.assertEqual(check.check(asked(sql), SETTINGS), "read")
                self.assertEqual(check.read(asked(sql), SETTINGS).sql, *(runs or [sql]))

    def test_the_rest_is_refused_with_a_reason(self) -> None:
        for label, sql in CASES["refused"]:
            with self.subTest(label), self.assertRaises(RefusedError) as caught:
                check.check(asked(sql), SETTINGS)
            self.assertTrue(str(caught.exception))

    def test_with_no_list_no_link_goes_through(self) -> None:
        with self.assertRaisesRegex(RefusedError, "@SALES is a link to another"):
            sql = asked("SELECT c FROM s.t@SALES")
            check.check(sql, SETTINGS | {"database_links": None})

    def test_a_refusal_says_how_to_write_it(self) -> None:
        said = {
            "SELECT update FROM s.t": 'write it as "UPDATE"',
            "SELECT q'[a' FROM DUAL": "does not end",
            "SELECT DBMS_METADATA.GET_DDL('USER', 'S') FROM DUAL": "PACKAGE_BODY",
            "SELECT c FROM s.t@other.world": "@other.world is a link",
        }
        for sql, why in said.items():
            with self.subTest(sql), self.assertRaises(RefusedError) as caught:
                check.check(asked(sql), SETTINGS)
            self.assertIn(why, str(caught.exception))


class Settings(unittest.TestCase):
    def test_they_hold_nothing_but_names_and_a_port(self) -> None:
        check.check_settings(SETTINGS)
        check.check_settings(SETTINGS | {"port": "2484", "server": "10.0.0.1"})
        for odd in (
            {"server": "dw.example.com:1521/DWPROD"},
            {"server": "(DESCRIPTION=x)"},
            {"port": "0"},
            {"user": "a[sys]"},
            {"user": 'a"b'},
        ):
            with self.subTest(odd), self.assertRaises(ValueError):
                check.check_settings(SETTINGS | odd)

    def test_a_password_is_of_one_server_one_port_and_one_user(self) -> None:
        self.assertEqual(
            check.login(SETTINGS), ("oracle/dw.example.com:1521/reader", "reader")
        )


if __name__ == "__main__":
    unittest.main()
