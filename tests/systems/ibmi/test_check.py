"""An IBM i takes one read, of its own system: the cases say which."""

import json
import unittest
from pathlib import Path

from base.errors import RefusedError
from systems.ibmi import check

CASES = json.loads(Path(__file__).with_name("cases.json").read_text(encoding="utf-8"))
SETTINGS = {"server": "as400.example.com", "user": "READER", "encryption": None}


def asked(sql: str) -> dict[str, object]:
    return {"args": [], "file": sql}


class Statements(unittest.TestCase):
    def test_what_only_reads_goes_through(self) -> None:
        # A case has what runs too, when it is written another way.
        for label, sql, *runs in CASES["let_through"]:
            with self.subTest(label):
                self.assertEqual(check.check(asked(sql), SETTINGS), "read")
                self.assertEqual(check.read(asked(sql)).sql, *(runs or [sql]))

    def test_the_rest_is_refused_with_a_reason(self) -> None:
        for label, sql in CASES["refused"]:
            with self.subTest(label), self.assertRaises(RefusedError) as caught:
                check.check(asked(sql), SETTINGS)
            self.assertTrue(str(caught.exception))

    def test_a_refusal_says_how_to_write_it(self) -> None:
        said = {
            "SELECT update FROM lib.t": 'write it as "UPDATE"',
            "SELECT 1 FROM other.lib.t": "other.lib.t has three parts",
            "DELETE FROM lib.t": "or a VALUES",
            "SELECT QSYS2.QCMDEXC('X') FROM sysibm.sysdummy1": "runs a command",
        }
        for sql, why in said.items():
            with self.subTest(sql), self.assertRaises(RefusedError) as caught:
                check.check(asked(sql), SETTINGS)
            self.assertIn(why, str(caught.exception))


class Settings(unittest.TestCase):
    def test_they_hold_nothing_but_names(self) -> None:
        check.check_settings(SETTINGS)
        check.check_settings(SETTINGS | {"server": "10.0.0.1"})
        for odd in (
            {"server": "as400;access=all"},
            {"server": "as400.example.com/lib"},
            {"server": "as400:8471"},
            {"user": "a;b"},
        ):
            with self.subTest(odd), self.assertRaises(ValueError):
                check.check_settings(SETTINGS | odd)

    def test_a_password_is_of_one_server_and_one_user(self) -> None:
        self.assertEqual(
            check.login(SETTINGS), ("ibmi/as400.example.com/READER", "READER")
        )


if __name__ == "__main__":
    unittest.main()
