"""A read of Oracle saves nothing, and says what it brought or why not."""

import socket
import ssl
import sys
import unittest
from collections.abc import Iterator
from datetime import datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from typing import Any
from unittest import mock

from base import passwords, ran
from base.systems import Outcome
from systems.sql import answer
from tests.systems.oracle import stand_in_driver as driver
from tests.systems.oracle.test_check import SETTINGS

# The driver is not among the program's own libraries: each has a Python of its own.
with mock.patch.dict(sys.modules, {"oracledb": driver}):
    from systems.oracle import run


class Reads(unittest.TestCase):
    def setUp(self) -> None:
        self.session = driver.Session()
        self.enterContext(mock.patch.object(driver, "session", self.session))
        kept = mock.patch.object(passwords, "kept", return_value="pass word")
        self.kept = self.enterContext(kept)
        self.looked = self.enterContext(mock.patch.object(run, "check_encrypts"))

    def ask(self, sql: str, *more: str, **settings: Any) -> Outcome:
        asked = {"args": more, "file": sql}
        return run.run(asked, SETTINGS | settings, "read")

    def test_what_ran_is_each_call_as_it_was_with_no_password(self) -> None:
        self.session.brings = {"SELECT 1 FROM DUAL": (["ID"], [(1,)])}
        ran.taken()
        self.ask("SELECT 1 FROM DUAL")
        first, *rest = [x["command"] for x in ran.taken()]
        self.assertTrue(first.startswith("oracledb.connect(user="), first)
        self.assertIn("password=***, ", first)
        self.assertNotIn("pass word", first)
        self.assertEqual(rest, self.session.asked)

    def test_a_read_comes_in_a_transaction_that_only_reads(self) -> None:
        rows = [(Decimal("1.50"), "a|b"), (2, None)]
        self.session.brings = {"SELECT 1 FROM DUAL": (["ID", "NAME"], rows)}
        outcome = self.ask("SELECT 1 FROM DUAL ;\n")
        self.assertEqual(outcome.text, "ID | NAME\n---\n1.50 | a\\|b\n2 | NULL")
        self.assertEqual((outcome.outcome, outcome.rows), ("done", 2))
        begins = ["SET TRANSACTION READ ONLY", "SELECT 1 FROM DUAL"]
        self.assertEqual(self.session.asked, begins)
        self.assertEqual(self.session.ended, ["rollback", "close"])
        self.assertIs(self.session.autocommit, False)
        self.assertLess(self.session.call_timeout, 300_000)
        self.assertTrue(driver.defaults.fetch_decimals)

    def test_a_long_text_comes_whole_or_says_that_it_does_not(self) -> None:
        long = driver.LOB("a" * 1_500_000)
        self.session.brings = {"SELECT 1 FROM DUAL": ([("C", "CLOB", None)], [(long,)])}
        outcome = self.ask("SELECT 1 FROM DUAL")
        self.assertEqual(
            (len(outcome.text), outcome.why), (len("C\n---\n") + 1_500_000, None)
        )
        self.assertGreater(run._MOST_OF_A_VALUE, answer.MAX_BYTES)

    def test_nothing_runs_if_the_transaction_could_change_something(self) -> None:
        self.session.brings = {run._BEGINS: driver.Error("ORA-01453: no")}
        outcome = self.ask("SELECT 1 FROM DUAL")
        self.assertEqual((outcome.outcome, outcome.why), ("failed", "ORA-01453: no"))
        self.assertEqual(self.session.asked, [run._BEGINS])

    def test_a_value_is_the_one_that_is_there(self) -> None:
        when = datetime(2026, 1, 2, 3, 4, 5, 6)
        months = SimpleNamespace(years=-1, months=-2)
        texts = driver.DbObject(["1", "é", None])
        numbers = driver.DbObject([1, 1.5, 1.2345678901234568e16], "NUMBER")
        point = {"X": ("NUMBER", Decimal("1.5")), "IN": ("OBJECT", texts)}
        parts = {
            "A": ("CLOB", driver.LOB("a text")),
            "B": ("INTERVAL_DS", timedelta(hours=-1)),
            "C": ("INTERVAL_YM", months),
            "D": ("TIMESTAMP_TZ", when),
            "E": ("BINARY_FLOAT", 0.10000000149011612),
        }
        values = {
            ("R", "BINARY_FLOAT", None): (0.10000000149011612, "0.1"),
            ("T", "TIMESTAMP", 9): (when, "2026-01-02 03:04:05.000006"),
            ("S", "TIMESTAMP", 6): (when, "2026-01-02 03:04:05.000006"),
            ("Z", "TIMESTAMP_TZ", 6): (when, "2026-01-02 03:04:05.000006"),
            ("C", "CLOB", None): (driver.LOB("a text"), "a text"),
            ("F", "BFILE", None): (driver.LOB("x.txt"), "(a file of the server: DIR/"),
            ("L", "TIMESTAMP_LTZ", 6): (when, "2026-01-02 03:04:05.000006"),
            ("J", "JSON", None): (
                {"a": Decimal("1.50"), "b": ["1", 1, None, 'é"']},
                '{"a": 1.50, "b": ["1", 1, null, "é\\\\""]}',
            ),
            ("K", "JSON", None): (
                {"a": [when]},
                '{"a": ["2026-01-02 03:04:05.000006"]}',
            ),
            ("D", "INTERVAL_DS", 9): (
                -timedelta(days=3, hours=4, minutes=5, seconds=6, milliseconds=700),
                "-3 04:05:06.7",
            ),
            ("E", "INTERVAL_DS", 6): (timedelta(hours=10), "0 10:00:00"),
            ("V", "VECTOR", None): ((1.5, 2.0), "[1.5, 2.0]"),
            ("Y", "INTERVAL_YM", None): (months, "-1-2"),
            ("O", "OBJECT", None): (
                driver.DbObject(point),
                '{"X": 1.5, "IN": ["1", "é", null]}',
            ),
            ("N", "OBJECT", None): (numbers, "[1, 1.5, 12345678901234568]"),
            ("P", "OBJECT", None): (
                driver.DbObject(parts),
                '{"A": "a text", "B": "-0 01:00:00", "C": "-1-2",'
                ' "D": "2026-01-02 03:04:05.000006", "E": 0.1}',
            ),
        }
        row = [value for value, _ in values.values()]
        rows = [row, [None] * len(row)]
        self.session.brings = {"SELECT 1 FROM DUAL": (list(values), rows)}
        outcome = self.ask("SELECT 1 FROM DUAL")
        _, _, shown, empty = outcome.text.splitlines()
        for (_, text), there in zip(values.values(), shown.split(" | "), strict=True):
            self.assertIn(text, there)
        self.assertEqual(set(empty.split(" | ")), {"NULL"})
        self.assertIn("may have more in D, T: TO_CHAR(", outcome.why)
        self.assertIn("in the database's, in L, P, Z: TO_CHAR(", outcome.why)
        self.assertIn("a number inside N comes right up to", outcome.why)
        self.assertIn("a time inside K comes with no zone", outcome.why)

    def test_a_date_before_the_year_one_is_said(self) -> None:
        def rows() -> Iterator[list[Any]]:
            yield [1]
            raise ValueError("year -44 is out of range")

        self.session.brings = {"SELECT 1 FROM DUAL": (["D"], rows())}
        outcome = self.ask("SELECT 1 FROM DUAL")
        self.assertEqual(outcome.outcome, "failed")
        self.assertIn("'SYYYY-MM-DD", outcome.why)

    def test_what_runs_is_what_was_checked(self) -> None:
        for given, runs in (
            ("SELECT 1 FROM DUAL; -- done", "SELECT 1 FROM DUAL"),
            ("SELECT 1 FROM DUAL\r\n/\r\n", "SELECT 1 FROM DUAL"),
            ("SELECT 1 FROM DUAL -- one\n;\n/* and */\n/", "SELECT 1 FROM DUAL"),
            ("SELECT ';--' FROM DUAL", "SELECT ';--' FROM DUAL"),
            ("SELECT 4 / 2 FROM DUAL", "SELECT 4 / 2 FROM DUAL"),
            ("SELECT q'[it's]' FROM DUAL", "SELECT 'it''s' FROM DUAL"),
            ("SELECT NQ'{a}b}' FROM DUAL", "SELECT N'a}b' FROM DUAL"),
            ("SELECT q'!a' b!', 'q''x' FROM DUAL", "SELECT 'a'' b', 'q''x' FROM DUAL"),
            ("SELECT q'xMAX'S BOXx' FROM DUAL", "SELECT 'MAX''S BOX' FROM DUAL"),
            ("SELECT q''it'' FROM DUAL", "SELECT 'it' FROM DUAL"),
            ("SELECT 1 /* q'[ */ FROM DUAL", "SELECT 1 /* q'[ */ FROM DUAL"),
        ):
            with self.subTest(given):
                self.session.asked.clear()
                self.ask(given)
                self.assertEqual(self.session.asked[1:], [runs])

    def test_it_is_encrypted_and_checked_unless_the_owner_says_not(self) -> None:
        for choice, name, proves in (
            (None, True, ssl.CERT_REQUIRED),
            ("checked", True, ssl.CERT_REQUIRED),
            ("unchecked", False, ssl.CERT_NONE),
        ):
            with self.subTest(choice):
                self.ask("SELECT 1 FROM DUAL", encryption=choice, port="2484")
                given = self.session.given[-1]
                self.assertEqual((given["protocol"], given["port"]), ("tcps", 2484))
                self.assertIs(given["ssl_server_dn_match"], name)
                self.assertEqual(given["ssl_context"].verify_mode, proves)
        self.looked.reset_mock()
        self.ask("SELECT 1 FROM DUAL", encryption="none")
        self.looked.assert_not_called()
        given = self.session.given[-1]
        self.assertEqual((given["protocol"], given["port"]), ("tcp", 1521))
        self.assertNotIn("ssl_context", given)

    def test_a_name_that_is_no_service_is_tried_as_a_sid(self) -> None:
        no_service = driver.Error('DPY-6001: Service "X" is not registered')
        self.session.refuses = {"service_name": no_service}
        ran.taken()
        self.assertEqual(self.ask("SELECT 1 FROM DUAL").outcome, "done")
        self.assertIn("sid", self.session.given[-1])
        service, sid, *_ = ran.taken()
        self.assertEqual(("exit" in service, sid["exit"]), (False, 0))
        self.session.refuses["sid"] = driver.Error("DPY-6003: SID")
        self.assertIn("DPY-6001", self.ask("SELECT 1 FROM DUAL").why)
        # With a wrong password it is not tried again, which could close the login.
        self.session.refuses = {"user": driver.Error("ORA-01017: invalid")}
        before = len(self.session.given)
        self.assertIn("ORA-01017", self.ask("SELECT 1 FROM DUAL").why)
        self.assertEqual(len(self.session.given), before + 1)

    def test_a_name_that_nobody_knows_is_said(self) -> None:
        self.session.refuses = {"user": socket.gaierror(11001, "getaddrinfo failed")}
        self.assertIn("server called dw.", self.ask("SELECT 1 FROM DUAL").why)

    def test_with_no_password_kept_nothing_is_reached(self) -> None:
        self.kept.return_value = None
        self.assertIn("Password…", self.ask("SELECT 1 FROM DUAL").why)
        self.assertEqual(self.session.given, [])

    def test_what_the_server_says_comes_without_where_to_read_of_it(self) -> None:
        more = "\nHelp: https://docs.oracle.com/error-help/db/ora-00942/"
        for text, why in {
            f"ORA-00942: table or view does not exist{more}": (
                "ORA-00942: table or view does not exist"
            ),
            "DPY-6001: Service X is not there (CONNECTION_ID=a/b+c==).": (
                "DPY-6001: Service X is not there."
            ),
            "DPY-4024: call timeout of 300000 ms exceeded": "it took too long",
            "DPY-3007: type X is not supported": "JSON_SERIALIZE(the column)",
            "DPY-3022: named time zones are not supported": "TO_CHAR(the column, 'YYYY",
            "DPY-6005: cannot connect. [SSL: CERTIFICATE_VERIFY_FAILED] x": (
                "did not prove who it is"
            ),
        }.items():
            self.session.brings = {"SELECT 1 FROM DUAL": driver.Error(text)}
            said = self.ask("SELECT 1 FROM DUAL").why
            self.assertIn(why, said)
            self.assertNotIn("https:", said)

    def test_the_test_says_who_got_in_and_whether_it_could_write(self) -> None:
        who = (["1", "2", "3"], [("READER", "DWPROD", "dw.example.com")])
        self.session.brings = {run._WHO: who, run._WRITES: (["1"], [(0,)])}
        said = run.test(SETTINGS).text
        self.assertIn("Signed in as READER\nOracle 19.22.0.0.0\nDatabase DWPROD", said)
        self.assertNotIn("could also change", said)
        self.session.brings[run._WRITES] = (["1"], [(3,)])
        self.assertIn("could also change", run.test(SETTINGS).text)
        self.session.brings[run._WRITES] = driver.Error("ORA-00942")
        self.assertIn("did not say whether this login", run.test(SETTINGS).text)


if __name__ == "__main__":
    unittest.main()
