"""MongoDB takes one command that only reads: the cases say which."""

import json
import unittest
from pathlib import Path

from base.errors import RefusedError
from systems.mongodb import check

CASES = json.loads(Path(__file__).with_name("cases.json").read_text(encoding="utf-8"))
SETTINGS = {
    "servers": ["db1.example.com", "db2.example.com:27018"],
    "database": "dw",
    "user": "reader",
    "logins": None,
    "encryption": None,
}


def asked(command: str, *more: str) -> dict[str, object]:
    return {"args": list(more), "file": command}


class Commands(unittest.TestCase):
    def test_what_only_reads_goes_through(self) -> None:
        for label, command in CASES["let_through"]:
            with self.subTest(label):
                self.assertEqual(check.check(asked(command), SETTINGS), "read")
                # What runs is what was asked, but for its database.
                same = json.loads(command)
                database = same.pop("$db", None)
                read = check.read(asked(command))
                self.assertEqual((read.command, read.database), (same, database))
                self.assertEqual(read.name, next(iter(same)))

    def test_the_rest_is_refused_with_a_reason(self) -> None:
        for label, command in CASES["refused"]:
            with self.subTest(label), self.assertRaises(RefusedError) as caught:
                check.check(asked(command), SETTINGS)
            self.assertTrue(str(caught.exception))

    def test_a_refusal_says_what_to_do(self) -> None:
        said = {
            "db.orders.find()": 'write it as {"find": "orders"',
            '{"find": "orders", "filter": {"a": 1, "a": 2}}': "a is twice",
            '{"find": "orders", "filter": {"a": NaN}}': '{"$numberDouble": "NaN"}',
            '{"dbstats": 1}': "These look like it: dbStats",
            '{"drop": "orders"}': "it changes data",
            '{"find": "orders", "query": {}}': "It takes filter, projection",
            '{"ping": 1, "a": 1}': "It takes nothing else",
            '{"find": "orders", "maxTimeMS": 5}': "Cela sets it",
            '{"aggregate": "o", "pipeline": [{"$mach": {}}]}': "like it: $match",
            '{"aggregate": "o", "pipeline": [{"$out": "x"}]}': "it changes data",
            '{"aggregate": "o", "pipeline": [], "explain": true}': '"explain": {',
            '{"mapReduce": "orders"}': "an aggregate",
            '{"find": "system.users"}': "usersInfo",
            '{"$match": {}}': "begins with its name",
            '{"find": "orders", "$db": "a.b"}': "has no space, dot",
            '{"serverStatus": 1, "maxTimeMS": 5}': "Cela sets it",
        }
        for command, why in said.items():
            with self.subTest(command), self.assertRaises(RefusedError) as caught:
                check.check(asked(command), SETTINGS)
            self.assertIn(why, str(caught.exception))

    def test_it_goes_in_a_file_with_how_many(self) -> None:
        find = '{"find": "orders"}'
        self.assertEqual(check.read(asked(find)).rows, 200)
        self.assertEqual(check.read(asked(find, "--rows", "7")).rows, 7)
        self.assertEqual(check.read({"args": [], "file": find}).name, "find")
        for request in (asked(find, find), asked(find, "--rows", "x"), asked(" ")):
            with self.assertRaises(RefusedError):
                check.read(request)


class Collections(unittest.TestCase):
    def test_each_one_that_a_command_reads_is_known(self) -> None:
        inside = [
            {"$lookup": {"from": "a", "as": "x", "pipeline": [{"$unionWith": "b"}]}},
            {"$facet": {"x": [{"$graphLookup": {"from": "c"}}]}},
            {"$unionWith": {"coll": "d", "pipeline": []}},
            {"$lookup": {"from": {"db": "other", "coll": "e"}, "as": "x"}},
            {"$match": {"from": "f"}},
            {"$unionWith": {"pipeline": [{"$documents": []}]}},
        ]
        for command, names in (
            ({"find": "orders"}, ["dw.orders"]),
            ({"dataSize": "dw.a.b"}, ["dw.a.b"]),
            ({"dataSize": "mydw.orders"}, ["mydw.orders"]),
            (
                {"aggregate": "orders", "pipeline": inside},
                ["dw.orders", "dw.a", "dw.b", "dw.c", "dw.d", "other.e"],
            ),
            ({"aggregate": 1, "pipeline": []}, []),
            ({"explain": {"count": "orders"}}, ["dw.orders"]),
            ({"dbStats": 1}, []),
        ):
            with self.subTest(command):
                found = check.collections(command, "dw")
                self.assertEqual([f"{of}.{one}" for of, one in found], names)


class Lists(unittest.TestCase):
    def test_nothing_is_both_let_through_and_left_out(self) -> None:
        known = check.COMMANDS.keys() | check.STAGES
        for command, fields in check.COMMANDS.items():
            known |= {*fields, *(f"{command} {field}" for field in fields)}
        self.assertEqual(known & check.LEFT_OUT.keys(), set())

    def test_the_stages_that_write_are_on_no_list(self) -> None:
        self.assertEqual({"$out", "$merge"} & check.STAGES, set())


class Settings(unittest.TestCase):
    def test_they_hold_nothing_but_names_and_ports(self) -> None:
        by_name = ["mongodb+srv://cluster0.example.mongodb.net"]
        check.check_settings(SETTINGS)
        check.check_settings(SETTINGS | {"servers": by_name, "logins": "dw"})
        check.check_settings(SETTINGS | {"user": None})
        for odd in (
            {"servers": ["mongodb://reader:word@db1.example.com/?authSource=dw"]},
            {"servers": ["reader:word@db1.example.com"]},
            {"servers": ["mongodb+srv://reader:word@cluster0.example.net"]},
            {"servers": [*by_name, "db1.example.com"]},
            {"servers": [f"{by_name[0]}:27017"]},
            {"servers": ["db1.example.com:0"]},
            {"servers": ["db1.example.com:"]},
            {"servers": ["db1.example.com/dw"]},
            {"database": "dw'"},
            {"database": "d w"},
            {"database": "dw.orders"},
            {"logins": "a=b"},
        ):
            with self.subTest(odd), self.assertRaises(ValueError) as caught:
                check.check_settings(SETTINGS | odd)
            # A password that was pasted is in no message.
            self.assertNotIn("word", str(caught.exception).replace("password", ""))

    def test_a_password_is_of_some_servers_and_of_where_the_login_is(self) -> None:
        where = "mongodb/db1.example.com,db2.example.com:27018"
        self.assertEqual(check.login(SETTINGS), (f"{where}/admin/reader", "reader"))
        there = check.login(SETTINGS | {"logins": "dw"})
        self.assertEqual(there, (f"{where}/dw/reader", "reader"))
        self.assertIsNone(check.login(SETTINGS | {"user": None}))


if __name__ == "__main__":
    unittest.main()
