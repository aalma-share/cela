"""A command of Azure runs only with the right account, and what it left comes back."""

import json
import os
import shlex
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from base.request import NAME
from systems.azure import check, cli, run
from tests.machine import CLOUD, Machine
from tests.systems.azure import stand_in_az

OWN = "11111111-1111-1111-1111-111111111111"
OTHER = "22222222-2222-2222-2222-222222222222"
TENANT = "33333333-3333-3333-3333-333333333333"
ELSEWHERE = "44444444-4444-4444-4444-444444444444"
SETTINGS = {"subscription": OWN, "signs_in_as": "reader@example.com", "tenant": None}
GROUP = f"/subscriptions/{OWN}/resourceGroups/rg-example"


def account(**other: Any) -> dict[str, Any]:
    return {
        "id": OWN,
        "name": "sub-data-dev",
        "tenant": TENANT,
        "user": "reader@example.com",
        "chosen": True,
        **other,
    }


class WithAStandIn(unittest.TestCase):
    """With an Azure CLI that says what each test needs, and reaches nothing."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.here = Path(tmp.name)
        self.signed_in(account())
        command = [sys.executable, stand_in_az.__file__, str(self.here)]
        self.enterContext(mock.patch.object(cli, "program", lambda: command))

    def says(self, **commands: tuple[str, str, int]) -> None:
        said = {name.replace("_", " "): each for name, each in commands.items()}
        self.said = {"account list": self.said["account list"], **said}
        self.write()

    def signed_in(self, *accounts: dict[str, Any]) -> None:
        self.said = {"account list": (json.dumps(accounts), "", 0)}
        self.write()

    def write(self) -> None:
        path = self.here / "says.json"
        path.write_text(json.dumps(self.said), encoding="utf-8")

    def asked(self) -> list[list[str]]:
        """Returns the commands that ran, but for the look at who is signed in."""
        lines = (self.here / "asked").read_text(encoding="utf-8").splitlines()
        self.assertEqual(json.loads(lines[0])[:3], ["account", "list", "--all"])
        return [json.loads(line) for line in lines[1:]]

    def run_it(self, line: str = "group list", **settings: Any) -> Any:
        request = {"args": shlex.split(line), "file": None}
        return run.run(request, SETTINGS | settings, "read")


class ACommand(WithAStandIn):
    def test_the_line_endings_of_windows_come_as_plain_ones(self) -> None:
        # On Windows the CLI prints each ending of the file as \r\r\n.
        self.says(group_list=("one\r\r\n\r\r\ntwo\rhalf\r\n", "", 0))
        self.assertEqual(self.run_it().text, "one\n\ntwo\rhalf\n")

    def test_what_it_prints_comes_back_with_what_ran(self) -> None:
        self.says(group_list=('[\r\n  "été"\r\n]\r\n', "WARNING: preview", 0))
        ended = self.run_it('group list --query "[].name | [0]"')
        self.assertEqual((ended.outcome, ended.why), ("done", None))
        self.assertEqual(ended.text, '[\n  "été"\n]\n')
        self.assertEqual(
            self.asked(),
            [["group", "list", "--query", "[].name | [0]", "--subscription", OWN]],
        )
        looked, ran = ended.ran
        # The whole line, with the program that starts it.
        began = subprocess.list2cmdline(cli.program())
        self.assertTrue(
            looked["command"].startswith(f"{began} account list --all -o json")
        )
        self.assertEqual(
            ran["command"],
            f'{began} group list --query "[].name | [0]" --subscription {OWN}',
        )
        self.assertEqual((looked["exit"], ran["exit"]), (0, 0))
        self.assertGreater(ran["seconds"], 0)

    def test_one_that_goes_wrong_says_what_azure_said(self) -> None:
        wrong = (
            "WARNING: something\n"
            "ERROR: (AuthorizationFailed) no 'Microsoft.OperationalInsights/workspaces/"
            f"query/read' over scope '{GROUP}/providers/Microsoft.Web/sites/app-1' or "
            f"https://management.azure.com{GROUP}\nCode: AuthorizationFailed\n"
        )
        self.says(group_list=("", wrong, 1))
        ended = self.run_it()
        self.assertEqual((ended.outcome, ended.text), ("failed", None))
        self.assertIn("Microsoft.OperationalInsights/workspaces/query/read", ended.why)
        self.assertIn(f"'{GROUP}/providers/Microsoft.Web/sites/app-1' or", ended.why)
        self.assertTrue(ended.why.endswith(f"https://management.azure.com{GROUP}"))
        self.assertNotIn("something", ended.why)
        self.assertEqual(ended.ran[1]["exit"], 1)
        for said, why in (("", "with the code 3"), ("it broke\n", "it broke")):
            self.says(group_list=("", said, 3))
            self.assertIn(why, self.run_it().why)

    def test_no_credential_goes_with_what_it_said(self) -> None:
        key = "Ab1/" * 12 + "=="
        for said in (
            f"ERROR: https://x/y?sv=1&sig=a%2Fb&se=2 {key}",
            f"token {key}",
            f"ERROR: {GROUP} {key}",
        ):
            self.says(group_list=("", said, 1))
            why = self.run_it().why
            self.assertIn("[taken out]", why)
            self.assertNotIn("Ab1/", why)
            self.assertNotIn("a%2Fb", why)

    def test_a_session_that_ended_says_who_renews_it(self) -> None:
        # As the CLI says it: its advice goes on lines of its own.
        advice = "Run the command below to authenticate interactively:\naz logout\n"
        for said in (
            f'ERROR: AADSTS50076: You must use it.\n{advice}az login --tenant "t"\n',
            "ERROR: Can't find token.\nTo re-authenticate, please run:\naz login\n",
            "ERROR: Please run 'az login' to setup account.",
        ):
            self.says(group_list=("", said, 1))
            with self.subTest(said):
                why = self.run_it().why
                self.assertIn("the owner runs az login", why)
                self.assertTrue(why.endswith(said.splitlines()[0]))
        self.says(group_list=("", "ERROR: it broke", 1))
        self.assertNotIn("az login", self.run_it().why)

    def test_too_long_an_answer_is_cut_and_says_so(self) -> None:
        self.says(group_list=("é" * 51_200, "", 0))
        self.assertIsNone(self.run_it().why)
        self.says(group_list=("é" * 51_201, "", 0))
        ended = self.run_it()
        self.assertEqual((ended.outcome, ended.text), ("done", "é" * 51_200))
        self.assertIn("only the first 51,200 of its 51,201 characters", ended.why)


class WhoIsSignedIn(WithAStandIn):
    def refused(self, said: str, line: str = "group list", **settings: Any) -> None:
        """Checks that nothing is asked of Azure, and why."""
        ended = self.run_it(line, **settings)
        self.assertEqual(ended.outcome, "refused")
        self.assertIn(said, ended.why)
        self.assertEqual(self.asked(), [])
        (self.here / "asked").unlink()

    def test_only_the_account_of_the_connection_may_be(self) -> None:
        self.signed_in()
        self.refused("nobody is signed in")
        self.signed_in(account(user="other@example.com"))
        self.refused("signed in too: other@example.com.")
        # Not even beside it: which of them a command takes is the CLI's to say.
        self.signed_in(account(), account(id=OTHER, user="admin@example.com"))
        self.refused("runs az logout --username admin@example.com")
        third = account(user="another@example.com")
        self.signed_in(account(), account(user="admin@example.com"), third)
        both = "admin@example.com and az logout --username another@example.com"
        self.refused(f"az logout --username {both}")

    def test_its_subscription_has_to_be_there(self) -> None:
        self.signed_in(account(id=OTHER))
        self.refused(f"the subscription {OWN} is not one of")
        self.signed_in(account())
        self.refused(f"in the tenant {ELSEWHERE}", tenant=ELSEWHERE)

    def test_the_case_of_an_id_or_of_an_account_is_the_same(self) -> None:
        self.signed_in(account(user="Reader@Example.com", tenant=TENANT.upper()))
        self.says(group_list=("[]", "", 0))
        ended = self.run_it(subscription=OWN.upper(), tenant=TENANT)
        self.assertEqual(ended.outcome, "done")

    def test_what_cannot_be_read_is_nobody(self) -> None:
        for text, said, code in (
            ("", "ERROR: it broke", 1),
            ("not json", "", 0),
            ("{}", "", 0),
            ("5", "", 0),
            ("null", "", 0),
            ('["x"]', "", 0),
            (json.dumps([account(user=None)]), "", 0),
            ('[{"id": "x"}]', "", 0),
        ):
            self.said = {"account list": (text, said, code)}
            self.write()
            with self.subTest(text):
                if text == "{}":
                    self.refused("nobody is signed in")
                else:
                    self.refused("does not say who is signed in")

    def test_what_goes_by_the_terminal_needs_its_tenant_there(self) -> None:
        away = account(id=OTHER, tenant=ELSEWHERE)
        self.signed_in(account(chosen=False), away)
        self.refused(f"az account set --subscription {OWN}", "ad signed-in-user show")
        self.signed_in(account(chosen=False), account(id=OTHER, chosen=False))
        self.refused("az account set", "ad signed-in-user show")
        # Another subscription of the same tenant does, and the rest takes its own.
        self.says(ad=("{}", "", 0), group_list=("[]", "", 0))
        self.signed_in(account(chosen=False), account(id=OTHER))
        self.says(ad=("{}", "", 0))
        self.assertEqual(self.run_it("ad signed-in-user show").outcome, "done")
        self.signed_in(account(chosen=False), away)
        self.says(group_list=("[]", "", 0))
        self.assertEqual(self.run_it().outcome, "done")


class WhatThereIs(WithAStandIn):
    def test_each_subscription_comes_with_what_a_connection_needs(self) -> None:
        self.signed_in(
            account(name="Sub Data (PRE)"),
            account(id=OTHER, name="2-app dev_", chosen=False),
            # A tenant with none.
            account(id=ELSEWHERE, tenant=ELSEWHERE, name="N/A", chosen=False),
        )
        ended = run.find()
        self.assertEqual((ended.outcome, ended.why), ("done", None))
        user = "reader@example.com"
        self.assertEqual(
            json.loads(ended.text),
            [
                {
                    "label": "2-app dev_",
                    "name": "app-dev",
                    "settings": {"subscription": OTHER, "signs_in_as": user},
                },
                {
                    "label": "Sub Data (PRE)",
                    "name": "sub-data-pre",
                    "settings": {"subscription": OWN, "signs_in_as": user},
                },
            ],
        )
        self.assertEqual(len(ended.ran), 1)
        # The list of accounts, and nothing else.
        self.assertEqual(self.asked(), [])

    def test_what_it_gives_makes_a_connection(self) -> None:
        self.signed_in(account(name="Überprüfung " + "x" * 80))
        [one] = json.loads(run.find().text)
        self.assertTrue(NAME.fullmatch(one["name"]), one["name"])
        check.check_settings(one["settings"] | {"tenant": None})

    def test_with_several_accounts_it_says_to_sign_out_the_others(self) -> None:
        self.signed_in(account(), account(id=OTHER, user="admin@example.com"))
        ended = run.find()
        self.assertEqual(ended.outcome, "done")
        self.assertIn("admin@example.com, reader@example.com", ended.why)
        self.assertIn("az logout --username", ended.why)
        self.assertEqual(len(json.loads(ended.text)), 2)

    def test_with_nothing_to_give_it_says_why(self) -> None:
        self.signed_in()
        self.assertIn("run az login in a terminal here", run.find().why)
        self.signed_in(account(id=TENANT))
        self.assertIn("sees no subscription", run.find().why)
        self.says(account_list=("", "ERROR: broken", 1))
        ended = run.find()
        self.assertEqual((ended.outcome, ended.text), ("failed", None))
        self.assertIn("broken", ended.why)
        self.signed_in(account(id=TENANT), account(id=ELSEWHERE, user="b@example.com"))
        self.assertIn("several accounts are signed in", run.find().why)

    def test_one_that_cannot_be_started_is_said(self) -> None:
        there = mock.patch.object(cli, "program", return_value=[str(self.here / "no")])
        with there:
            for ended in (run.find(), run.test(SETTINGS), self.run_it()):
                self.assertEqual(ended.outcome, "failed")
                self.assertIn("the Azure CLI could not be started: ", ended.why)


class TheTest(WithAStandIn):
    def test_it_says_who_where_and_what_it_sees(self) -> None:
        groups = [f"rg-{number}" for number in range(22)]
        both = ('["2.92.0", "1.0.4"]', "", 0)
        self.says(group_list=(json.dumps(groups), "", 0), version=both)
        ended = run.test(SETTINGS)
        self.assertEqual((ended.outcome, ended.why), ("done", None))
        self.assertEqual(
            ended.text,
            "Signed in as reader@example.com\n"
            f"Subscription sub-data-dev, {OWN}\n"
            "Azure CLI 2.92.0\n"
            "Data Factory, with the extension datafactory 1.0.4\n"
            f"Resource groups: {', '.join(groups[:20])} and 2 more",
        )
        self.assertEqual(len(ended.ran), 3)
        self.says(group_list=("[]", "", 0), version=('["2.92.0", null]', "", 0))
        ended = run.test(SETTINGS)
        self.assertEqual(ended.outcome, "done")
        self.assertIn("none that this account may see", ended.text)
        self.assertIn("az extension add --name datafactory", ended.text)

    def test_what_fails_is_said(self) -> None:
        self.says(group_list=("", "ERROR: no way in", 1), version=("", "ERROR: x", 1))
        ended = run.test(SETTINGS)
        self.assertEqual((ended.outcome, ended.why), ("failed", "ERROR: no way in"))
        self.assertIn("sub-data-dev", ended.text)
        # What is not known is not said to be missing.
        self.assertNotIn("Data Factory", ended.text)
        self.signed_in()
        ended = run.test(SETTINGS)
        self.assertEqual(ended.outcome, "failed")
        self.assertIn("nobody is signed in", ended.why)


class TheProgram(unittest.TestCase):
    """Where the CLI is. Windows' own way is checked as far as another machine can."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.here = Path(tmp.name).resolve()

    def test_on_windows_it_is_its_python_and_never_its_batch_file(self) -> None:
        (self.here / "wbin").mkdir()
        batch = self.here / "wbin" / "az.cmd"
        with (
            mock.patch.object(cli.sys, "platform", "win32"),
            mock.patch.object(cli.shutil, "which", lambda name: str(batch)),
        ):
            with self.assertRaisesRegex(cli.NotThereError, "no Python of its own"):
                cli.program()
            (self.here / "python.exe").touch()
            python, *rest = cli.program()
        self.assertEqual(python, str(self.here / "python.exe"))
        *how, start = rest
        self.assertEqual(how, ["-X", "utf8", "-IB"])
        code = Path(start).read_text(encoding="utf-8")
        self.assertIn('runpy.run_module("azure.cli"', code)
        compile(code, start, "exec")

    def test_one_that_is_not_there_is_said(self) -> None:
        request = {"args": ["group", "list"], "file": None}
        with mock.patch.object(cli.shutil, "which", lambda name: None):
            for platform in ("win32", "darwin"):
                with mock.patch.object(cli.sys, "platform", platform):
                    ended = run.run(request, SETTINGS, "read")
                self.assertEqual(ended.outcome, "failed")
                self.assertIn("the Azure CLI, az, is not on this machine", ended.why)

    def test_what_is_set_for_it(self) -> None:
        say = "import os, json; print(json.dumps(dict(os.environ)))"
        with mock.patch.object(cli, "program", lambda: [sys.executable, "-c", say]):
            given = json.loads(cli.run([]).text)
        self.assertEqual(given["AZURE_EXTENSION_USE_DYNAMIC_INSTALL"], "no")
        self.assertEqual(given["AZURE_CORE_COLLECT_TELEMETRY"], "no")
        self.assertEqual(given["AZURE_AUTO-UPGRADE_ENABLE"], "no")
        self.assertEqual(given["AZURE_CORE_OUTPUT"], "json")


@unittest.skipIf(sys.platform == "win32", "its az is a script, and Windows' is not")
class AllOfIt(Machine):
    """A request from the command to its answer, with a stand-in az on the path."""

    def test_a_request_is_answered_and_what_ran_is_written_down(self) -> None:
        bin_folder = self.tmp / "bin"
        bin_folder.mkdir()
        az = bin_folder / "az"
        az.write_text(
            f'#!/bin/sh\nexec "{sys.executable}" "{stand_in_az.__file__}"'
            f' "{bin_folder}" "$@"\n',
            encoding="utf-8",
        )
        az.chmod(stat.S_IRWXU)
        says = {
            "account list": (json.dumps([account()]), "", 0),
            "group list": ('["rg-data"]', "", 0),
        }
        (bin_folder / "says.json").write_text(json.dumps(says), encoding="utf-8")
        path = f"{bin_folder}{os.pathsep}{os.environ['PATH']}"
        self.enterContext(mock.patch.dict(os.environ, {"PATH": path}))
        self.connect(CLOUD, "azure")
        status, out, errors = self.cela(
            "ask", "cloud-dev", "group", "list", stand_in_system=False
        )
        self.assertEqual((status, out), (0, 'outcome: done\n["rg-data"]\n'), errors)
        received, _, ended = self.lines()
        self.assertEqual(received["environment"], "dev")
        self.assertEqual(
            [(x["command"], x["exit"]) for x in ended["ran"]][1:],
            [(f"{az} group list --subscription {OWN}", 0)],
        )
        (self.tmp / "command").write_text("group delete\n", encoding="utf-8")
        status, out, _ = self.cela(
            *("ask", "cloud-dev", "--file", str(self.tmp / "command")),
            stand_in_system=False,
        )
        self.assertEqual((status, out.split("\n")[0]), (1, "outcome: refused"))
        # What never ran has nothing to say of it.
        *_, received, ended = self.lines()
        self.assertEqual([received["step"], ended["step"]], ["received", "ended"])
        self.assertNotIn("ran", ended)


if __name__ == "__main__":
    unittest.main()
