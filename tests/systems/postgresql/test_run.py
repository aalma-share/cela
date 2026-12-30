"""A read of PostgreSQL saves nothing, and says what it brought or why not."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from base import passwords, ran
from base.systems import Outcome
from tests.systems.postgresql import stand_in_driver as driver
from tests.systems.postgresql.test_check import SETTINGS

# The driver is not among the program's own libraries: each has a Python of its own.
THERE = {
    "psycopg": driver,
    "psycopg.adapt": driver.adapt,
    "psycopg.conninfo": driver.conninfo,
}
with mock.patch.dict(sys.modules, THERE):
    from systems.postgresql import run


class Reads(unittest.TestCase):
    def setUp(self) -> None:
        # The process of a request begins in a folder that goes with it.
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(folder)
        self.session = driver.Session()
        self.enterContext(mock.patch.object(driver, "session", self.session))
        self.brings()
        kept = mock.patch.object(passwords, "kept", return_value="pass word")
        self.kept = self.enterContext(kept)

    def brings(self, **kept: tuple[str, str]) -> None:
        kept = {"read_only": "on", "plain": "on"} | kept
        self.session.brings[run._IS_IT] = (["1", "2"], [tuple(kept.values())])

    def ask(self, sql: str, *more: str, **settings: Any) -> Outcome:
        asked = {"args": more, "file": sql}
        return run.run(asked, SETTINGS | settings, "read")

    def test_what_ran_is_each_call_as_it_was_with_no_password(self) -> None:
        self.session.brings["SELECT 1"] = (["id"], [("1",)])
        ran.taken()
        self.ask("SELECT 1")
        first, *rest = [x["command"] for x in ran.taken()]
        self.assertTrue(first.startswith("psycopg.connect(host="), first)
        self.assertIn("password=***, ", first)
        self.assertNotIn("pass word", first)
        self.assertEqual(rest.pop(0), "session.read_only = True")
        self.assertEqual(rest, self.session.asked)

    def test_a_read_comes_with_its_columns_and_takes_back_what_it_did(self) -> None:
        rows = [("1", "a|b"), ("2", None)]
        self.session.brings["SELECT 1"] = (["id", "name"], rows)
        outcome = self.ask("SELECT 1 ;\n")
        self.assertEqual(outcome.text, "id | name\n---\n1 | a\\|b\n2 | NULL")
        self.assertEqual((outcome.outcome, outcome.rows), ("done", 2))
        self.assertEqual(self.session.ended, ["read", "rollback", "close"])
        wanted = run._AS_IT_HAS_TO_BE.format(milliseconds=295_000)
        self.assertEqual(self.session.asked[0], wanted)

    def test_no_more_rows_are_read_than_those_asked_for(self) -> None:
        rows = iter([("1",), ("2",), ("3",), ("4",), ("5",)])
        self.session.brings["SELECT 1"] = (["id"], rows)
        outcome = self.ask("SELECT 1", "--rows", "2")
        self.assertEqual((outcome.rows, list(rows)), (2, [("4",), ("5",)]))
        # The read ends there, before the session does.
        self.assertEqual(self.session.ended[-3:], ["read", "rollback", "close"])

    def test_a_read_with_no_rows_or_no_columns_is_one_too(self) -> None:
        self.session.brings["SELECT 1"] = (["id", "name"], [])
        ran.taken()
        outcome = self.ask("SELECT 1")
        self.assertEqual(
            [x["command"] for x in ran.taken()[-2:]],
            [
                "session.pgconn.prepare(b'', b'SELECT 1')",
                "session.pgconn.describe_prepared(b'')",
            ],
        )
        self.assertEqual((outcome.text, outcome.rows), ("id | name\n---", 0))
        self.session.brings["SELECT 1"] = ([], [(), ()])
        self.assertIn("brought no table", self.ask("SELECT 1").why)

    def test_nothing_runs_in_a_session_that_could_write_or_read_another_way(
        self,
    ) -> None:
        for odd in ({"read_only": "off"}, {"plain": "off"}):
            self.brings(**odd)
            outcome = self.ask("SELECT 1")
            self.assertEqual(outcome.outcome, "failed")
            self.assertNotIn("SELECT 1", self.session.asked)
            self.assertEqual(self.session.ended[-2:], ["rollback", "close"])

    def test_a_value_is_the_one_that_is_there(self) -> None:
        self.ask("SELECT 1")
        loaders = self.session.given["context"].adapters.loaders
        self.assertEqual(loaders[0]().load(b"infinity"), "infinity")
        self.assertEqual(loaders[0]().load(memoryview("été".encode())), "été")
        self.assertEqual(loaders[17]().load(memoryview(b"\\x00ff")), b"\x00\xff")

    def test_it_is_encrypted_and_checked_unless_the_owner_says_not(self) -> None:
        self.ask("SELECT 1")
        given = self.session.given
        self.assertEqual(
            (given["sslmode"], given["sslrootcert"], given["port"]),
            ("verify-full", "trusted.pem", "5432"),
        )
        self.assertTrue(Path("trusted.pem").exists())
        self.ask("SELECT 1", encryption="unchecked", port="6432")
        given = self.session.given
        self.assertEqual((given["sslmode"], given["port"]), ("require", "6432"))
        self.assertNotIn("password", given["require_auth"])
        self.ask("SELECT 1", encryption="none")
        given = self.session.given
        self.assertEqual(
            (given["sslmode"], given["require_auth"]), ("disable", "scram-sha-256")
        )

    def test_with_no_password_kept_it_says_what_to_do(self) -> None:
        self.kept.return_value = None
        outcome = self.ask("SELECT 1")
        self.assertIn("Password…", outcome.why)
        self.assertEqual(self.session.given, {})

    def test_a_setting_with_a_password_does_not_go(self) -> None:
        for value in (
            "curl -u r:x https://b/%f -o %p",
            "curl -sfu r:x https://b/%f -o %p",
            "curl -H 'Authorization: Bearer x' https://b/%f",
            "smbclient //b/wal -U r%%x -c 'put %p'",
            "lftp -u r,x b",
            "sshpass -p x scp b:/wal/%f %p",
            "openssl enc -k x -in %p",
            "fetch --token x %f",
        ):
            seen = [("ssl_passphrase_command", ""), ("restore_command", value)]
            self.session.brings[run._MAY_HAVE_A_PASSWORD] = (["1", "2"], seen)
            for sql in (
                "SHOW ALL",
                "show RESTORE_COMMAND",
                "SELECT * FROM pg_settings",
                "SELECT current_setting('restore_' || 'command')",
            ):
                outcome = self.ask(sql)
                self.assertEqual((outcome.outcome, outcome.text), ("refused", None))
                self.assertIn("restore_command has a password", outcome.why)
            # The rest is not held for it.
            for sql in ("SELECT 1 AS app_settings", "SHOW work_mem", "SHOW time zone"):
                self.assertEqual(self.ask(sql).outcome, "done")

    def test_how_it_gets_into_another_does_not_go_with_a_password(self) -> None:
        for value, outcome in (
            ("host=p user=r password=x", "refused"),
            ("what nobody can read", "refused"),
            ("", "done"),
            ("host=mysql1 passfile=/x/.pgpass sslkey=/x/r.key", "done"),
        ):
            seen = [("archive_command", ""), ("primary_conninfo", value)]
            self.session.brings[run._MAY_HAVE_A_PASSWORD] = (["1", "2"], seen)
            for sql in ("SHOW ALL", "SHOW primary_conninfo"):
                self.assertEqual(self.ask(sql).outcome, outcome, value)
            self.assertEqual(self.ask("SHOW archive_command").outcome, "done")

    def test_what_says_a_password_does_not_go_whatever_it_is(self) -> None:
        seen = [("ssl_passphrase_command", "echo x")]
        self.session.brings[run._MAY_HAVE_A_PASSWORD] = (["1", "2"], seen)
        self.assertEqual(self.ask("SHOW ALL").outcome, "refused")

    def test_a_setting_with_none_is_read(self) -> None:
        for value in (
            "",
            "rsync -a %p backup@b:/wal/%f",
            "rsync -au /wal/%f b:/wal/%f",
            "test ! -f /wal/%f && cp -p %p /wal/%f",
            "pgbackrest --stanza=main --output=/x/%f archive-push %p",
            "psql -U postgres -c 'SELECT 1'",
        ):
            seen = [("archive_command", value)]
            self.session.brings[run._MAY_HAVE_A_PASSWORD] = (["1", "2"], seen)
            self.assertEqual(self.ask("SHOW ALL").outcome, "done", value)

    def test_what_the_server_says_comes_in_its_words(self) -> None:
        no_column = driver.Error('column "x" does not exist', "42703", 'Use "y".')
        for said, why in (
            (no_column, 'column "x" does not exist. Use "y"'),
            (driver.Error("canceling statement", "57014"), "the server stopped it"),
            (driver.Error("the connection\nis lost"), "the connection is lost"),
        ):
            self.session.brings["SELECT 1"] = said
            outcome = self.ask("SELECT 1")
            self.assertEqual(outcome.outcome, "failed")
            self.assertTrue(outcome.why.startswith(why), outcome.why)

    def test_who_does_not_get_in_says_what_may_be_done(self) -> None:
        for said, why in {
            "server does not support SSL, but SSL was required": "chooses none",
            "SSL error: certificate verify failed": "did not prove who it is",
            'server certificate for "a" does not match host name "b"': "of that name",
            'authentication method requirement "scram-sha-256" failed: server'
            " requested a cleartext password": "Encryption checked",
            'password authentication failed for user "reader"': "password auth",
            'database "certificates" does not exist': "failed: database",
            "no. Multiple connection attempts failed. All failures were: no": ": no.",
        }.items():
            self.session.brings["connect"] = driver.Error(f"connection failed: {said}")
            outcome = self.ask("SELECT 1")
            self.assertEqual(outcome.outcome, "failed")
            self.assertIn(why, outcome.why)
            self.assertNotIn("Multiple", outcome.why)

    def test_the_test_says_who_got_in_and_whether_it_could_write(self) -> None:
        self.session.brings[run._WHO] = (["1", "2", "3"], [("reader", "18.4", "dw")])
        for writes, last in (
            ((["1"], [("f",)]), "Database dw"),
            ((["1"], [("t",)]), "login could also"),
            (driver.Error("no", "42501"), "did not say whether"),
        ):
            self.session.brings[run._WRITES] = writes
            said = run.test(SETTINGS).text
            self.assertIn("Signed in as reader\nPostgreSQL 18.4\nDatabase dw", said)
            self.assertIn(last, said.splitlines()[-1])


if __name__ == "__main__":
    unittest.main()
