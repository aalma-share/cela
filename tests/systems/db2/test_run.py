"""A read of Db2 saves nothing, and says what it brought or why not."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from base import passwords, ran
from base.systems import Outcome
from tests.systems.db2 import stand_in_driver as driver
from tests.systems.db2.test_check import SETTINGS

# The driver is not among the program's own libraries: each has a Python of its own.
with mock.patch.dict(sys.modules, {"ibm_db": driver}):
    from systems.db2 import run


class Reads(unittest.TestCase):
    def setUp(self) -> None:
        # The process of a request begins in a folder that goes with it.
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(folder)
        self.session = driver.Session()
        self.enterContext(mock.patch.object(driver, "session", self.session))
        kept = mock.patch.object(passwords, "kept", return_value="pass word")
        self.kept = self.enterContext(kept)
        self.looked = self.enterContext(mock.patch.object(run, "check_encrypts"))

    def ask(self, sql: str, *more: str, **settings: Any) -> Outcome:
        asked = {"args": more, "file": sql}
        return run.run(asked, SETTINGS | settings, "read")

    def test_what_ran_is_each_call_as_it_was_with_no_password(self) -> None:
        self.session.brings = {"SELECT 1": (["ID"], [(1,)])}
        ran.taken()
        self.ask("SELECT 1")
        first, *rest = [x["command"] for x in ran.taken()]
        shown = self.session.address.replace("PWD=pass word;", "PWD=***;")
        self.assertNotEqual(shown, self.session.address)
        self.assertEqual(first, f"ibm_db.connect({shown!r}, '', '', {{102: 0}})")
        self.assertEqual(rest, self.session.asked)

    def test_a_read_comes_with_its_columns_and_takes_back_what_it_did(self) -> None:
        self.session.brings = {"SELECT 1": (["ID", "NAME"], [(1, "a|b"), (2, None)])}
        outcome = self.ask("SELECT 1 ;\n")
        self.assertEqual(outcome.text, "ID | NAME\n---\n1 | a\\|b\n2 | NULL")
        self.assertEqual((outcome.outcome, outcome.rows), ("done", 2))
        self.assertEqual(self.session.ended, ["rollback", "close"])
        self.assertEqual(self.session.given, {102: driver.SQL_AUTOCOMMIT_OFF})

    def test_nothing_runs_if_the_driver_would_save_it(self) -> None:
        self.session.saves = driver.SQL_AUTOCOMMIT_ON
        outcome = self.ask("SELECT 1")
        self.assertEqual((outcome.outcome, self.session.asked), ("failed", []))
        self.assertEqual(self.session.ended, ["rollback", "close"])

    def test_a_value_is_the_one_that_is_there(self) -> None:
        # The driver calls `real` a REAL, a DOUBLE and a DECFLOAT, with other digits.
        columns = [("R", "real", 7), ("D", "real", 15), ("X", "real", 34)]
        columns.append(("ÉTÉ Ł", "xml", 0))
        rows = [
            (0.10000000149011612, 0.1234567890123, "1.50", run._BEFORE_AN_XML + "<a/>"),
            [None] * 4,
        ]
        self.session.brings = {"VALUES 1": (columns, rows)}
        outcome = self.ask("VALUES 1")
        self.assertIn("R | D | X | ÉTÉ Ł\n", outcome.text)
        self.assertIn("\n0.1 | 0.1234567890123 | 1.50 | <a/>\n", outcome.text)
        self.assertIsNone(outcome.why)
        # A time of Python has no 24:00:00, nor more than six digits of its seconds.
        for kind in ("Timestamp", "Time", "Date"):
            self.assertIn(f";Map{kind}Describe=1;", self.session.address)

    def test_it_is_encrypted_and_checked_unless_the_owner_says_not(self) -> None:
        self.ask("VALUES 1")
        self.assertIn(";Security=SSL;", self.session.address)
        self.assertIn(";SSLClientHostnameValidation=Basic;", self.session.address)
        self.assertNotIn("Authentication", self.session.address)
        self.assertIn("PORT=50000;", self.session.address)
        self.assertTrue(Path("trusted.pem").exists())
        self.ask("VALUES 1", encryption="none", port="446")
        self.assertNotIn("SSL", self.session.address)
        self.assertIn(";Authentication=SERVER_ENCRYPT;", self.session.address)
        self.assertIn("PORT=446;", self.session.address)

    def test_a_letter_of_two_places_leaves_nothing_out(self) -> None:
        # The driver sends as many places as there are letters.
        for sql in ("VALUES '\U0001f600', '\U0001f600', 10", "VALUES 'é', 10"):
            ran.taken()
            self.ask(sql)
            self.assertEqual(ran.taken()[-1]["command"], self.session.asked[-1])
            places = self.session.asked[-1].encode("utf-16-le")
            sent = places[: len(self.session.asked[-1]) * 2].decode("utf-16-le")
            self.assertEqual(sent.rstrip(" "), sql)

    def test_a_password_that_would_say_more_is_not_sent(self) -> None:
        for odd in ("a;Security=none", "{a}", " Zq1", "Zq1 ", "Zq1\t", "Zqé1"):
            self.kept.return_value = odd
            outcome = self.ask("VALUES 1")
            self.assertEqual((outcome.outcome, self.session.address), ("failed", ""))
            self.assertNotIn(odd, outcome.why)
        self.kept.return_value = None
        self.assertIn("Password…", self.ask("VALUES 1").why)

    def test_what_the_server_says_comes_without_the_names_of_the_driver(self) -> None:
        said = {
            "Statement Execute Failed: [IBM][CLI Driver][DB2/LINUXX8664] SQL0204N "
            ' "S.X" is an undefined name.'
            "  SQLSTATE=42704\r SQLCODE=-204": (
                'SQL0204N "S.X" is an undefined name. SQLSTATE=42704'
            ),
            "[IBM][CLI Driver][DB2/LINUXX8664] SQL0952N  Processing was cancelled due"
            " to an interrupt.  SQLSTATE=57014 SQLCODE=-952": "it took too long",
            # It proved who it is already.
            '[IBM][CLI Driver][DB2/LINUXX8664] SQL0206N  "SSL_FLAG" is not valid.'
            "  SQLSTATE=42703 SQLCODE=-206": (
                'SQL0206N "SSL_FLAG" is not valid. SQLSTATE=42703'
            ),
        }
        for text, why in said.items():
            self.session.brings = {"VALUES 1": Exception(text)}
            self.assertTrue(self.ask("VALUES 1").why.startswith(why))
        self.assertEqual(self.session.ended, ["rollback", "close"] * len(said))
        for text, why in {
            'SQL30082N  Security processing failed with reason "17" ("UNSUPPORTED'
            ' FUNCTION").  SQLSTATE=08001': "only takes the password in",
            'SQL30082N  Security processing failed with reason "24" ("USERNAME AND/OR'
            ' PASSWORD INVALID").  SQLSTATE=08001': 'reason "24"',
            'SQL20576N  It could not be done, with reason "1"': "not prove who it is",
        }.items():
            self.session.brings = {"connect": Exception(f"[IBM][CLI Driver] {text}")}
            self.assertIn(why, self.ask("VALUES 1").why)

    def test_the_test_says_who_got_in_and_whether_it_could_write(self) -> None:
        who = (["1", "2"], [("READER  ", "DW")])
        none, some = (["1"], [(0,)]), (["1"], [(3,)])
        refused, older = Exception("SQL0551N"), Exception("SQL0206N")
        reads, writes, unknown = (
            "Database DW",
            "login could also",
            "did not say whether",
        )
        for of_tables, of_schemas, last in (
            (none, none, reads),
            (none, older, reads),
            (some, none, writes),
            (none, some, writes),
            (refused, some, writes),
            (refused, none, unknown),
            (none, refused, unknown),
        ):
            self.session.brings = {
                run._WHO: who,
                run._WRITES: of_tables,
                run._WRITES_IN_A_SCHEMA: of_schemas,
            }
            said = run.test(SETTINGS).text
            self.assertIn("Signed in as READER\nDB2/LINUXX8664 11.05.0900", said)
            self.assertIn(last, said.splitlines()[-1])


if __name__ == "__main__":
    unittest.main()
