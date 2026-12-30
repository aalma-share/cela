"""A read of an IBM i saves nothing, and says what it brought or why not."""

import sys
import unittest
from typing import Any
from unittest import mock

from base import passwords, ran
from base.systems import Outcome
from tests.systems.ibmi import stand_in_driver as driver
from tests.systems.ibmi.test_check import SETTINGS

# The driver is not among the program's own libraries: each has a Python of its own.
with mock.patch.dict(sys.modules, {"jpype": driver}):
    from systems.ibmi import run


class Reads(unittest.TestCase):
    def setUp(self) -> None:
        self.session = driver.Session()
        self.enterContext(mock.patch.object(driver, "session", self.session))
        kept = mock.patch.object(passwords, "kept", return_value="pass word")
        self.kept = self.enterContext(kept)
        self.encrypts = self.enterContext(mock.patch.object(run, "encrypts"))

    def ask(self, sql: str, *more: str, **settings: Any) -> Outcome:
        asked = {"args": more, "file": sql}
        return run.run(asked, SETTINGS | settings, "read")

    def test_what_ran_is_each_call_as_it_was_with_no_password(self) -> None:
        self.session.brings["SELECT 1"] = (["ID"], [("1",)])
        ran.taken()
        self.ask("SELECT 1")
        java, first, *rest = [x["command"] for x in ran.taken()]
        for each in self.session.started:
            self.assertIn(repr(each), java)
        self.assertEqual(self.session.given["password"], "pass word")
        shown = self.session.given | {"password": "***"}
        address = self.session.address
        self.assertEqual(first, f"AS400JDBCDriver.connect({address!r}, {shown!r})")
        self.assertEqual(rest.pop(0), "session.setAutoCommit(False)")
        self.assertEqual(rest, self.session.asked)

    def test_a_read_comes_with_its_columns_and_takes_back_what_it_did(self) -> None:
        rows = [("1", "a|b"), ("2", None)]
        self.session.brings["SELECT 1"] = (["ID", "NAME"], rows)
        outcome = self.ask("SELECT 1 ;\n")
        self.assertEqual(outcome.text, "ID | NAME\n---\n1 | a\\|b\n2 | NULL")
        self.assertEqual((outcome.outcome, outcome.rows), ("done", 2))
        self.assertEqual(self.session.ended, ["rollback", "close"])
        self.assertFalse(self.session.saves or self.session.escapes)
        self.assertTrue(0 < self.session.seconds < 300)

    def test_no_more_rows_are_read_than_those_asked_for(self) -> None:
        rows = iter([("1",), ("2",), ("3",), ("4",)])
        self.session.brings["SELECT 1"] = (["ID"], rows)
        outcome = self.ask("SELECT 1", "--rows", "2")
        self.assertEqual((outcome.rows, list(rows)), (2, [("4",)]))

    def test_a_value_is_the_one_that_is_there(self) -> None:
        came = driver.Results
        row = (b"\xc1\xc2", None, "", came.BAD, came.NO_DIGIT, came.CUT)
        columns = [("A", driver.BINARY), ("B", driver.BINARY), *"CDEF"]
        self.session.brings["SELECT 1"] = (columns, [row])
        last = self.ask("SELECT 1").text.splitlines()[-1]
        # What is not a number where one should be is not told as a NULL.
        bad = run._NOT_OF_ITS_TYPE
        self.assertEqual(last, f"0xc1c2 | NULL |  | {bad} | {bad} | {run._CUT}")

    def test_nothing_runs_in_a_session_that_could_write(self) -> None:
        with mock.patch.object(driver.Session, "isReadOnly", return_value=False):
            outcome = self.ask("SELECT 1")
        self.assertEqual((outcome.outcome, self.session.asked), ("failed", []))
        with mock.patch.object(driver.Session, "getAutoCommit", return_value=True):
            outcome = self.ask("SELECT 1")
        self.assertEqual((outcome.outcome, self.session.asked), ("failed", []))
        self.assertEqual(self.session.ended, ["rollback", "close"] * 2)

    def test_its_java_is_the_drivers_own_and_opens_no_window(self) -> None:
        self.ask("SELECT 1")
        java, *options, jar = self.session.started
        self.assertEqual(
            run.Path(java).parts[-4:], ("java", "bin", "server", "jvm.dll")
        )
        self.assertEqual(run.Path(jar).name, "jt400.jar")
        self.assertIn("-Djavax.net.ssl.trustStoreType=Windows-ROOT", options)
        self.assertIn("-Djava.awt.headless=true", options)
        self.session.brings["java"] = OSError("[WinError 126] The module was not found")
        outcome = self.ask("SELECT 1")
        self.assertEqual(outcome.outcome, "failed")
        self.assertTrue(outcome.why.startswith("its Java did not start"))

    def test_it_is_encrypted_unless_the_owner_says_not(self) -> None:
        self.ask("SELECT 1")
        given = self.session.given
        self.assertEqual(
            (given["secure"], given["access"], given["prompt"]),
            ("true", "read only", "false"),
        )
        self.assertEqual((given["user"], given["password"]), ("READER", "pass word"))
        self.assertEqual(self.session.address, "jdbc:as400://as400.example.com")
        self.encrypts.assert_called_once_with("as400.example.com", 9476)
        self.encrypts.reset_mock()
        self.ask("SELECT 1", encryption="none")
        self.assertEqual(self.session.given["secure"], "false")
        self.encrypts.assert_not_called()

    def test_one_with_no_encryption_says_what_the_owner_chooses(self) -> None:
        for answers, why in (
            ({"return_value": False}, "has no encryption. If"),
            (
                {"side_effect": OSError("actively refused it")},
                "actively refused it. If",
            ),
        ):
            self.encrypts.configure_mock(**answers)
            said = self.ask("SELECT 1").why
            self.assertIn(why, said)
            self.assertIn("chooses none as its Encryption", said)
            self.assertEqual(self.session.given, {})

    def test_with_no_password_kept_it_says_what_to_do(self) -> None:
        self.kept.return_value = None
        self.assertIn("Password…", self.ask("SELECT 1").why)
        self.assertEqual(self.session.started, ())

    def test_what_the_system_says_comes_in_its_words(self) -> None:
        no_table = "[SQL0204] T in S type *FILE not found."
        for said, why in (
            (driver.JException(no_table, "42704"), no_table),
            (driver.JException("cancelled", "HY008"), "the system stopped it: it took"),
            (driver.JException(None), "the driver of the IBM i did not say why"),
        ):
            self.session.brings["SELECT 1"] = said
            outcome = self.ask("SELECT 1")
            self.assertEqual(outcome.outcome, "failed")
            self.assertTrue(outcome.why.startswith(why), outcome.why)

    def test_who_does_not_get_in_says_what_may_be_done(self) -> None:
        for said, why in {
            "(PKIX path building failed)": "did not prove who it is",
            "The user ID or password is not correct.": "The user ID or password",
        }.items():
            self.session.brings["connect"] = driver.JException(said)
            outcome = self.ask("SELECT 1")
            self.assertEqual(outcome.outcome, "failed")
            self.assertIn(why, outcome.why)

    def test_the_test_says_who_got_in_and_what_it_may_do(self) -> None:
        self.session.brings[run._WHO] = (["1", "2"], [("READER", "S100")])
        for rights, last in (
            ((["1"], [("*ALLOBJ *JOBCTL",)]), "This login could also change"),
            ((["1"], [(None,)]), "Whether this login could also"),
            (driver.JException("no", "42501"), "Whether this login could also"),
        ):
            self.session.brings[run._RIGHTS] = rights
            said = run.test(SETTINGS).text
            self.assertIn("Signed in as READER\nIBM i 07.05.0000 V7R5m0\n", said)
            self.assertIn("System S100", said)
            self.assertIn(last, said.splitlines()[-1])


if __name__ == "__main__":
    unittest.main()
