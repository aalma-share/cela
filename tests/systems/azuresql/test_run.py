"""Azure SQL is read with the session of az login, and only with the right one."""

import json
import struct
import sys
from typing import Any
from unittest import mock

from base import ran
from base.request import NAME
from base.systems import Outcome, systems
from systems.azuresql import check, run
from tests.systems.azure.test_run import ELSEWHERE, OTHER, OWN, WithAStandIn, account
from tests.systems.sqlserver import stand_in_driver as driver

SERVER = "sql-example-dev.database.windows.net"
SETTINGS = {
    "server": SERVER,
    "database": "dw",
    "subscription": OWN,
    "signs_in_as": "reader@example.com",
}
TOKEN = "eyJ0.invented.token"


def database(name: str, server: str = "sql-example-dev") -> str:
    group = f"/subscriptions/{OWN}/resourceGroups/rg-example"
    return f"{group}/providers/Microsoft.Sql/servers/{server}/databases/{name}"


class WithADriver(WithAStandIn):
    """With an Azure CLI and a driver that reach nothing."""

    def setUp(self) -> None:
        super().setUp()
        self.session = driver.Session()
        self.session.brings = {"SELECT 1": [(["n"], [(1,)])]}
        self.enterContext(mock.patch.dict(sys.modules, {"mssql_python": driver}))
        self.enterContext(mock.patch.object(driver, "session", self.session))
        self.gives(TOKEN + "\n")

    def gives(self, text: str, said: str = "", code: int = 0) -> None:
        self.says(**{"account get-access-token": (text, said, code)})

    def ask(self, sql: str = "SELECT 1", **settings: Any) -> Outcome:
        return run.run({"args": [], "file": sql}, SETTINGS | settings, "read")


class Reads(WithADriver):
    def test_the_token_goes_to_the_driver_and_is_written_nowhere(self) -> None:
        ended = self.ask()
        self.assertEqual((ended.outcome, ended.text), ("done", "n\n---\n1"))
        self.assertEqual(
            self.asked()[-1],
            ["account", "get-access-token", "--resource"]
            + ["https://database.windows.net/", "--subscription", OWN]
            + ["--query", "accessToken", "-o", "tsv"],
        )
        given = self.session.given["attrs_before"][1256]
        self.assertEqual(struct.unpack("<I", given[:4])[0], len(given) - 4)
        self.assertEqual(given[4:].decode("utf-16-le"), TOKEN)
        self.assertNotIn(TOKEN, self.session.address)
        self.assertNotIn(TOKEN, str(ended))
        self.assertEqual([line["exit"] for line in ended.ran], [0, 0])
        connects, *rest = [x["command"] for x in ran.taken()[-3:]]
        self.assertTrue(connects.endswith("timeout=15, attrs_before=***)"), connects)
        self.assertEqual(rest, self.session.asked)

    def test_it_is_always_encrypted_and_proves_who_it_is(self) -> None:
        self.ask()
        self.assertEqual(
            self.session.address,
            f"Server=tcp:{SERVER};Database=dw;Encrypt=yes;TrustServerCertificate=no",
        )
        self.assertEqual(self.session.ended, ["cursor", "rollback", "close"])

    def test_with_another_account_it_is_not_reached(self) -> None:
        for accounts, why in (
            ([account(), account(id=OTHER, user="b@example.com")], "b@example.com"),
            ([account(user="b@example.com")], "works only with reader@example.com"),
            ([account(id=OTHER)], "is not one of reader@example.com's"),
            ([], "nobody is signed in"),
        ):
            with self.subTest(why):
                self.signed_in(*accounts)
                ended = self.ask()
                self.assertEqual(ended.outcome, "refused")
                self.assertIn(why, ended.why)
                self.assertEqual(self.session.address, "")
                self.assertEqual(run.test(SETTINGS).outcome, "failed")

    def test_with_no_subscription_any_of_the_only_tenant_is_named(self) -> None:
        self.signed_in(account(id=OTHER, chosen=False), account())
        self.gives(TOKEN + "\n")
        self.assertEqual(self.ask(subscription=None).outcome, "done")
        asked = self.asked()[-1]
        self.assertEqual(asked[asked.index("--subscription") + 1], OTHER)

    def test_with_no_subscription_and_several_tenants_none_is_guessed(self) -> None:
        self.signed_in(account(), account(id=OTHER, tenant=ELSEWHERE))
        self.gives(TOKEN + "\n")
        ended = self.ask(subscription=None)
        self.assertEqual(ended.outcome, "refused")
        self.assertIn("is in several tenants", ended.why)
        self.assertEqual((self.asked(), self.session.address), ([], ""))
        self.assertEqual(self.ask().outcome, "done")

    def test_a_session_that_gives_no_token_says_who_renews_it(self) -> None:
        said = "ERROR: expired\nTo re-authenticate, please run:\naz login\n"
        for code in (1, 0):
            self.gives("", said, code)
            ended = self.ask()
            self.assertEqual(ended.outcome, "refused")
            self.assertIn("the owner runs az login", ended.why)
            self.assertEqual(self.session.address, "")

    def test_what_the_server_says_comes_as_the_reason(self) -> None:
        said = "[Microsoft][ODBC Driver 18 for SQL Server][SQL Server]Cannot open"
        self.session.brings["connect"] = driver.Error(said, "42000", 40615)
        ended = self.ask()
        self.assertEqual((ended.outcome, ended.why), ("failed", "Cannot open (40615)"))
        self.assertEqual(len(ended.ran), 2)

    def test_its_test_says_who_and_where(self) -> None:
        from systems.sqlserver import run as sql

        who = ("reader@example.com", None, "SQL Azure", "12.0.2000.8", "dw", 0)
        self.session.brings |= {
            sql._WHO: [(["x"], [who])],
            sql._DATABASES: [(["name"], [("dw",), ("master",)])],
        }
        ended = run.test(SETTINGS)
        self.assertEqual(
            ended.text,
            "Signed in as reader@example.com\nSQL Server 12.0.2000.8, SQL Azure\n"
            "Database dw. It can open: dw, master",
        )


class WhatThereIs(WithADriver):
    def test_with_none_chosen_azure_is_asked_nothing(self) -> None:
        there = account(name="B", id=ELSEWHERE), account(name="a")
        self.signed_in(*there, account(id=OTHER, tenant=OTHER))
        ended = run.find()
        self.assertEqual((ended.outcome, ended.why), ("done", None))
        wanted = [{"label": "a", "within": OWN}, {"label": "B", "within": ELSEWHERE}]
        self.assertEqual(json.loads(ended.text), wanted)
        self.assertEqual(self.asked(), [])

    def test_only_the_chosen_one_is_asked(self) -> None:
        self.signed_in(account(id=ELSEWHERE), account())
        self.says(resource_list=(json.dumps([database("dw")]), "", 0))
        run.find(OWN)
        [asked] = self.asked()
        self.assertEqual(asked[asked.index("--subscription") + 1], OWN)
        self.assertIn("is not one of", run.find(OTHER).why)
        self.assertEqual(len(self.asked()), 2)

    def test_each_database_comes_with_what_a_connection_needs(self) -> None:
        ids = [database("master"), database("dw"), database("DW Stage", "sql-2")]
        self.says(resource_list=(json.dumps(ids), "", 0))
        ended = run.find(OWN)
        self.assertEqual((ended.outcome, ended.why), ("done", None))
        found = json.loads(ended.text)
        self.assertEqual(
            [(x["label"], x["name"]) for x in found],
            [
                ("DW Stage, in sql-2", "dw-stage-sql-2"),
                ("dw, in sql-example-dev", "dw-sql-example-dev"),
            ],
        )
        self.assertEqual(found[1]["settings"], SETTINGS)
        fields = {field.key for field in systems()["azuresql"].fields}
        for each in found:
            self.assertTrue(NAME.fullmatch(each["name"]))
            self.assertEqual(set(each["settings"]), fields)
            check.check_settings(each["settings"])

    def test_a_subscription_that_cannot_be_read_is_said(self) -> None:
        self.says(resource_list=("", "ERROR: AuthorizationFailed", 3))
        ended = run.find(OWN)
        self.assertEqual(ended.outcome, "failed")
        self.assertIn(
            "sub-data-dev could not be read: ERROR: AuthorizationFailed", ended.why
        )
        for odd in ("<html>", "null", "[1]"):
            self.says(resource_list=(odd, "", 0))
            self.assertEqual(run.find(OWN).outcome, "failed")

    def test_that_is_said_too_when_several_accounts_are_signed_in(self) -> None:
        other = account(id=ELSEWHERE, user="other@example.com")
        self.signed_in(account(), other)
        self.says(resource_list=("", "ERROR: AuthorizationFailed", 3))
        why = run.find(OWN).why
        self.assertIn("several accounts are signed in", why)
        self.assertIn("sub-data-dev could not be read: ERROR: AuthorizationFailed", why)

    def test_with_nothing_to_give_it_says_why(self) -> None:
        self.says(resource_list=("[]", "", 0))
        self.assertIn("no database of Azure SQL was found", run.find(OWN).why)
        self.signed_in(account(id=ELSEWHERE, tenant=ELSEWHERE))
        self.assertIn("sees no subscription", run.find().why)
        self.signed_in()
        self.assertIn("run az login in a terminal here", run.find(OWN).why)
