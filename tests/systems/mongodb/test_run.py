"""A command of MongoDB brings documents as they are, and says why it brings none."""

import json
import os
import sys
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest import mock

from base import passwords, ran
from base.systems import Outcome
from systems.sql import answer
from tests.systems.mongodb import stand_in_driver as driver
from tests.systems.mongodb.test_check import SETTINGS

# The driver is not among the program's own libraries: each has a Python of its own.
with mock.patch.dict(sys.modules, driver.MODULES):
    from systems.mongodb import run

FIND = '{"find": "orders"}'
BY_NAME = ["mongodb+srv://cluster0.example.mongodb.net"]


class Reads(unittest.TestCase):
    def setUp(self) -> None:
        # The process of a request begins in a folder that goes with it.
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(folder)
        self.client = driver.MongoClient
        there = [{"name": "orders"}, {"name": "codes"}]
        kept = {"brings": {"listCollections": there}, "asked": [], "ended": []}
        for name, value in (kept | {"given": {}}).items():
            self.enterContext(mock.patch.object(self.client, name, value))
        password = mock.patch.object(passwords, "kept", return_value="pass word")
        self.kept = self.enterContext(password)

    def ask(self, command: str, *more: str, **settings: Any) -> Outcome:
        asked = {"args": more, "file": command}
        return run.run(asked, SETTINGS | settings, "read")

    def test_what_ran_is_each_call_as_it_was_with_no_password(self) -> None:
        ran.taken()
        self.ask(FIND, user="reader")
        first, ping, *rest = [x["command"] for x in ran.taken()]
        self.assertTrue(ping.startswith("client['admin'].command('ping', "), ping)
        self.assertEqual(self.client.given["password"], "pass word")
        self.assertTrue(first.startswith("MongoClient(["), first)
        self.assertIn("password=***", first)
        self.assertNotIn("pass word", first)
        self.assertEqual(len(rest), len(self.client.asked))
        for shown, (where, command) in zip(rest, self.client.asked, strict=True):
            self.assertTrue(shown.startswith(f"client[{where!r}]."), shown)
            self.assertIn(repr(command), shown)

    def test_each_document_is_a_line_of_json_as_it_is(self) -> None:
        self.client.brings["find"] = [
            {"_id": driver.ObjectId("a" * 24), "city": "Genève", "text": 'a|b\\\n"'},
            {"at": datetime(1900, 1, 1), "of": [{"at": datetime(2026, 1, 31, 9)}]},
            {"id": driver.Binary(bytes(range(16)), 4), "none": None, "n": 7.0},
        ]
        outcome = self.ask(FIND)
        self.assertEqual((outcome.outcome, outcome.rows), ("done", 3))
        self.assertIn("Genève", outcome.text)
        self.assertEqual(
            [json.loads(line) for line in outcome.text.split("\n")],
            [
                {"_id": {"$oid": "a" * 24}, "city": "Genève", "text": 'a|b\\\n"'},
                {
                    "at": {"$date": "1900-01-01T00:00:00.000Z"},
                    "of": [{"at": {"$date": "2026-01-31T09:00:00.000Z"}}],
                },
                {
                    "id": {"$uuid": "00010203-0405-0607-0809-0a0b0c0d0e0f"},
                    "none": None,
                    "n": 7.0,
                },
            ],
        )
        self.assertEqual(self.client.ended, ["cursor", "client"])

    def test_no_more_are_read_than_those_asked_for(self) -> None:
        documents = iter([{"n": n} for n in range(5)])
        self.client.brings["find"] = documents
        outcome = self.ask(FIND, "--rows", "2")
        self.assertEqual((outcome.rows, list(documents)), (2, [{"n": 3}, {"n": 4}]))
        self.assertIn("only the first 2 documents", outcome.why)
        # The server is asked for one more, which says that there are more.
        self.assertEqual(self.client.asked[0][1]["limit"], 3)
        self.ask('{"find": "orders", "limit": 1}')
        self.assertEqual(self.client.asked[1][1]["limit"], 1)

    def test_what_does_not_fit_is_said(self) -> None:
        # As if an answer had room for less, so that filling it takes no time.
        self.enterContext(mock.patch.object(answer, "MAX_BYTES", 960 * 1024))
        self.client.brings["find"] = [{"n": n, "t": "x" * 400_000} for n in range(5)]
        outcome = self.ask(FIND)
        self.assertEqual(outcome.rows, 2)
        self.assertIn("only the first 2 documents, since no more fit", outcome.why)
        self.client.brings["find"] = [{"t": "é" * 400_000}]
        outcome = self.ask(FIND)
        self.assertIn("only the beginning of the first document", outcome.why)
        self.assertTrue(outcome.text.startswith('{"t": "éé'))

    def test_each_value_goes_as_mongodb_has_it(self) -> None:
        self.ask(
            '{"find": "orders", "filter": {"_id": {"$oid": "' + "a" * 24 + '"}, "at":'
            ' {"$gte": {"$date": "2026-01-31"}, "$lt": {"$date":'
            ' "2026-02-01T02:00:00.289+02:00"}},'
            ' "code": {"$regex": "^A", "$ne": "A1"}}}'
        )
        ((_, sent),) = self.client.asked
        self.assertIsInstance(sent["filter"]["_id"], driver.ObjectId)
        self.assertEqual(
            sent["filter"]["at"],
            {
                "$gte": datetime(2026, 1, 31, tzinfo=UTC),
                "$lt": datetime(2026, 2, 1, microsecond=289000, tzinfo=UTC),
            },
        )
        # Nothing that is beside a pattern is lost.
        self.assertEqual(sent["filter"]["code"], {"$regex": "^A", "$ne": "A1"})

    def test_a_value_that_is_not_what_it_says_is_told(self) -> None:
        for value in ('{"$oid": "x"}', '{"$date": "yesterday"}', "9223372036854775808"):
            outcome = self.ask(
                f'{{"find": "orders", "filter": {value}, "skip": {value}}}'
            )
            self.assertEqual(outcome.outcome, "refused")
            self.assertIn("not as MongoDB has it", outcome.why)
        for value in (
            '{"$undefined": true}',
            '{"$regularExpression": {"pattern": "a", "options": "z"}}',
        ):
            outcome = self.ask(f'{{"find": "orders", "filter": {{"a": {value}}}}}')
            self.assertEqual(outcome.outcome, "refused")
        self.assertEqual(self.client.asked, [])

    def test_bytes_that_are_no_text_are_told(self) -> None:
        self.client.brings["find"] = [{"n": n, "t": "a\ufffd"} for n in range(3)]
        why = self.ask(FIND, "--rows", "2").why
        self.assertIn("brings more. A \ufffd may be in the place of bytes", why)

    def test_it_goes_to_its_database_and_for_a_time(self) -> None:
        self.client.brings |= {"aggregate": [{"n": 1}], "find": [{"n": 1}]}
        for command, where in (
            (FIND, "dw"),
            ('{"find": "t", "$db": "other"}', "other"),
            ('{"listDatabases": 1}', "admin"),
            ('{"usersInfo": 1}', "dw"),
        ):
            self.ask(command)
            database, sent = self.client.asked[-1]
            self.assertEqual((database, sent["maxTimeMS"]), (where, 295_000))
            self.assertNotIn("$db", sent)
        # An aggregate answers with no document unless it is asked for a cursor.
        aggregate = '{"aggregate": "orders", "pipeline": []}'
        self.client.asked.clear()
        self.ask(aggregate)
        self.ask(f'{{"explain": {aggregate}}}')
        sent = [command for _, command in self.client.asked]
        self.assertEqual(sent[0]["cursor"], {})
        (explain,) = [one["explain"] for one in sent if "explain" in one]
        self.assertEqual(explain["cursor"], {})

    def test_a_collection_that_is_not_there_is_not_taken_for_an_empty_one(self) -> None:
        nothing = {
            "find": ('{"find": "%s"}', []),
            "count": ('{"count": "%s"}', {"n": 0, "ok": 1.0}),
            "distinct": ('{"distinct": "%s", "key": "a"}', {"values": [], "ok": 1.0}),
            "collStats": ('{"collStats": "%s"}', {"count": 0, "ok": 1.0}),
            "dataSize": ('{"dataSize": "dw.%s"}', {"numObjects": 0, "ok": 1.0}),
            "aggregate": ('{"aggregate": "%s", "pipeline": []}', [{"n": []}]),
        }
        for name, (command, brings) in nothing.items():
            self.client.brings[name] = brings
            why = self.ask(command % "Orders").why
            self.assertIn("there is no Orders in dw that this login sees", why)
            self.assertTrue(why.endswith("These look like it: orders"))
            self.assertNotIn("there is no", self.ask(command % "orders").why or "")
        self.assertEqual(self.ask('{"find": "orders"}').why, "it brought nothing")
        # One of the system is told too, and so is one of another database.
        for command, why in (
            ('{"find": "system.profile"}', "does not see system.profile in dw"),
            ('{"dataSize": "other.nope"}', "no nope in other"),
        ):
            self.client.brings["find"] = []
            self.assertIn(why, self.ask(command).why)
        # The servers' own database does not list all that it has.
        sessions = '{"count": "system.sessions", "$db": "config"}'
        self.assertIsNone(self.ask(sessions).why)
        # When nobody can tell, it is not said.
        self.client.brings["listCollections"] = driver.OperationFailure("no", 13)
        self.assertEqual(self.ask('{"find": "Orders"}').why, "it brought nothing")

    def test_a_database_with_nothing_may_be_one_that_is_not_there(self) -> None:
        self.client.brings["listCollections"] = []
        for command in ("dbStats", "listCollections"):
            why = self.ask(f'{{"{command}": 1, "$db": "DW"}}').why
            self.assertIn("DW: this login sees no collection in it", why)
        # Some logins see how many there are, and may read none.
        self.client.brings["dbStats"] = {"raw": {"one": {"collections": 4}}}
        self.assertIsNone(self.ask('{"dbStats": 1}').why)

    def test_what_is_not_documents_comes_whole_without_what_is_the_driver_s(
        self,
    ) -> None:
        said = {"collections": 3, "ok": 1.0, "$clusterTime": {}, "operationTime": 1}
        self.client.brings["dbStats"] = said
        self.assertEqual(self.ask('{"dbStats": 1}').text, '{\n "collections": 3\n}')
        for written, why in ((2, None), (9, "only the last 2 lines of 9")):
            log = {"log": ['{"t": 1}\n', "b"], "totalLinesWritten": written}
            self.client.brings["getLog"] = log
            outcome = self.ask('{"getLog": "global"}')
            self.assertEqual(outcome.text, '{"t": 1}\nb\n')
            self.assertEqual(outcome.why and outcome.why[: len(why or "")], why)
        # Of one that does not fit, the newest is what stays.
        self.enterContext(mock.patch.object(answer, "MAX_BYTES", 960 * 1024))
        log = {"log": ["x" * 900_000, "a" * 90_000, "b"], "totalLinesWritten": 3}
        self.client.brings["getLog"] = log
        outcome = self.ask('{"getLog": "global"}')
        self.assertEqual(outcome.text[-4:], "a\nb\n")
        self.assertIn("only the last 2 lines of 3", outcome.why)

    def test_how_it_goes_in(self) -> None:
        self.ask(FIND)
        given = self.client.given
        self.assertEqual(given["servers"], SETTINGS["servers"])
        self.assertEqual(
            [given[key] for key in ("tls", "tlsCAFile", "username", "authSource")],
            [True, "trusted.pem", "reader", "admin"],
        )
        self.assertTrue(Path("trusted.pem").exists())
        self.assertFalse(given["directConnection"])
        self.ask(FIND, encryption="unchecked", servers=["db1.example.com"])
        self.assertTrue(self.client.given["tlsAllowInvalidCertificates"])
        self.assertTrue(self.client.given["directConnection"])
        self.ask(FIND, encryption="none", user=None, servers=BY_NAME)
        self.assertEqual(self.client.given["tls"], False)
        self.assertNotIn("password", self.client.given)
        self.assertFalse(self.client.given["directConnection"])
        # It has the library's own default.
        self.assertNotIn("appname", self.client.given)

    def test_with_no_password_kept_it_says_what_to_do(self) -> None:
        self.kept.return_value = None
        self.assertIn("Password…", self.ask(FIND).why)
        self.assertEqual(self.client.given, {})

    def test_what_goes_wrong_is_said_in_few_words(self) -> None:
        refuses = driver.OperationFailure
        # As a server of 8.2 says it, and one of 4.4.
        of_the_driver = (
            ', maxTimeMS: 9, lsid: { id: UUID("cedcdad3") }, $clusterTime: {'
            " clusterTime: Timestamp(1, 1), signature: { hash: BinData(0, DB), keyId:"
            ' 7 } }, $db: "dw", $readPreference: { mode: "primaryPreferred" } }'
        )
        sent = f'{{ find: "t", filter: {{ a: "x, $x: y" }}{of_the_driver}'
        kept = '{ find: "t", filter: { a: "x, $x: y" } }'
        for said, why in (
            (refuses("operation exceeded time limit", 50), "the server stopped it"),
            (refuses("bad value", 2), "bad value"),
            (refuses(f"not authorized: {sent}", 13), f"{kept}. This login may not"),
            (refuses(f"Failed to parse: {sent}. No 'let'.", 9), f"{kept}. No 'let'."),
            (refuses("Command find requires authentication", 13), "asks for a login"),
            (driver.PyMongoError("connection\nclosed"), "connection closed"),
            (driver.BSONError("not valid"), "not valid"),
        ):
            self.client.brings["find"] = said
            outcome = self.ask(FIND)
            self.assertEqual(outcome.outcome, "failed")
            self.assertIn(why, outcome.why)
            self.assertNotIn("lsid", outcome.why)

    def test_who_does_not_get_in_says_what_may_be_done(self) -> None:
        nobody = driver.ServerSelectionTimeoutError
        after = "(configured timeouts: x), Timeout: 20s, Topology Description: x"
        too_old = "Server at db1:27017 reports wire version"
        not_proven = "db1:1: [SSL: CERTIFICATE_VERIFY_FAILED] no"
        for said, why in (
            (driver.OperationFailure("Authentication failed.", 18), "its password or"),
            (nobody(f"{not_proven} {after}"), f"who it is: {not_proven}. Its"),
            (nobody(f"db1:1: refused {after}"), "db1:1: refused"),
            (driver.PyMongoError(f"{too_old} 8, but"), "it is a MongoDB 4.2, and"),
            (driver.PyMongoError(f"{too_old} 2, but"), "a MongoDB older than 3.0"),
        ):
            self.client.brings["ping"] = said
            with mock.patch.object(run, "check_encrypts"):
                outcome = self.ask(FIND)
            self.assertEqual(outcome.outcome, "failed")
            self.assertIn(why, outcome.why)
            self.assertNotIn("Topology", outcome.why)

    def test_a_server_asked_with_the_wrong_encryption_is_told_apart(self) -> None:
        self.client.brings["ping"] = driver.ServerSelectionTimeoutError("closed")
        with mock.patch.object(run, "encrypts", return_value=True):
            why = self.ask(FIND, encryption="none").why
        self.assertIn("only answers with encryption", why)
        with mock.patch("systems.sql.connect.encrypts", return_value=False) as looked:
            why = self.ask(FIND).why
        self.assertIn("does not answer with encryption", why)
        looked.assert_called_once_with("db1.example.com", 27017)
        # Nobody there, so it is as the driver says it.
        with mock.patch("systems.sql.connect.encrypts", side_effect=OSError):
            self.assertEqual(self.ask(FIND).why, "closed")

    def test_the_test_says_who_got_in_and_whether_it_could_write(self) -> None:
        reads = {"resource": {"db": "dw"}, "actions": ["find"]}
        writes = {"resource": {"db": "dw"}, "actions": ["find", "insert"]}
        for users, may, there, last in (
            (["reader"], [reads], ["orders"], "Database dw"),
            (["reader"], [reads], [], "Its name goes with its capitals"),
            (["writer"], [reads, writes], ["orders"], "This login could also change"),
            ([], [], ["orders"], "Whoever reaches this server could also"),
        ):
            self.client.brings |= {
                "listCollections": [{"name": name} for name in there],
                "buildInfo": {"version": "8.2.2"},
                "hello": {"setName": "rs0"},
                "connectionStatus": {
                    "authInfo": {
                        "authenticatedUsers": [{"user": x, "db": "dw"} for x in users],
                        "authenticatedUserPrivileges": may,
                    }
                },
            }
            said = run.test(SETTINGS).text.split("\n")
            signed_in = f"Signed in as {users[0]}, of dw" if users else "With no login"
            self.assertEqual(said[:2], [signed_in, "MongoDB 8.2.2, replica set rs0"])
            self.assertIn(last, said[-1])


if __name__ == "__main__":
    unittest.main()
