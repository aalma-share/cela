"""Azure SQL goes by the check of SQL Server, with no other server."""

import unittest
from typing import Any

from base.errors import RefusedError
from systems.azuresql import check
from tests.systems.azuresql.test_run import SETTINGS
from tests.systems.sqlserver.test_check import CASES


def asked(sql: str) -> dict[str, Any]:
    return {"args": [], "file": sql}


class AsSqlServer(unittest.TestCase):
    def test_what_is_refused_there_is_refused_here(self) -> None:
        for label, sql in CASES["refused"]:
            with self.subTest(label), self.assertRaises(RefusedError):
                check.check(asked(sql), SETTINGS)

    def test_no_other_server_is_read(self) -> None:
        with self.assertRaises(RefusedError):
            check.check(asked("SELECT a FROM other.dw.dbo.t"), SETTINGS)
        self.assertEqual(check.check(asked("SELECT a FROM dw.dbo.t"), SETTINGS), "read")


class Settings(unittest.TestCase):
    def test_its_token_goes_to_an_address_of_microsofts_alone(self) -> None:
        for server in (
            "sql-example-dev",
            "sql.example.com",
            "x.database.windows.net.example.com",
            "x.database.windows.net;Encrypt=no",
            "x.database.windows.net\n",
            "x@example.com/.database.windows.net",
            ".database.windows.net",
            "x.database.windows.net:1433",
            # An `i` with no dot and a long `s`, which are other letters in a name.
            "x.database.w\u0131ndows.net",
            "x.databa\u017fe.windows.net",
        ):
            with self.subTest(server), self.assertRaises(ValueError):
                check.check_settings(SETTINGS | {"server": server})
        for server in (
            "SQL-dw.database.windows.net",
            "mi.0123abcd.database.windows.net",
            "mi.public.0123abcd.database.windows.net,3342",
        ):
            with self.subTest(server):
                check.check_settings(SETTINGS | {"server": server})

    def test_the_rest_is_what_each_one_is(self) -> None:
        for wrong in (
            {"database": "dw;UID=x"},
            {"database": ""},
            {"subscription": "sub-data-dev"},
            {"subscription": ""},
            {"signs_in_as": "reader"},
        ):
            with self.subTest(wrong), self.assertRaises(ValueError):
                check.check_settings(SETTINGS | wrong)

    def test_the_subscription_may_be_missing(self) -> None:
        check.check_settings(SETTINGS | {"subscription": None})
