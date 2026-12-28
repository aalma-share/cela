"""A read of Azure DevOps runs only with the right account and no saved token."""

import json
import shlex
import sys
import tempfile
import unittest
from typing import Any
from unittest import mock

from base.request import NAME
from systems.azure import cli
from systems.devops import check, run
from tests.systems.azure.test_run import ELSEWHERE, OTHER, WithAStandIn, account

SETTINGS = {"organization": "contoso", "signs_in_as": "reader@example.com"}
OWN = "https://dev.azure.com/contoso"
BOTH = ('["2.88.0", "1.0.11"]', "", 0)


class WithDevOps(WithAStandIn):
    def run_it(self, line: str = "repos list", **settings: Any) -> Any:
        request = {"args": shlex.split(line), "file": None}
        return run.run(request, SETTINGS | settings, "read")


class ACommand(WithDevOps):
    def test_what_it_prints_comes_back_with_what_ran(self) -> None:
        self.says(repos_list=('["été"]', "", 0))
        ended = self.run_it("repos list --query [].name")
        self.assertEqual((ended.outcome, ended.text), ("done", '["été"]'))
        asked = ["repos", "list", "--query", "[].name", "--organization", OWN]
        self.assertEqual(self.asked(), [[*asked, "--detect", "false"]])
        self.assertEqual(len(ended.ran), 2)

    def test_only_the_account_of_the_connection_may_be_signed_in(self) -> None:
        self.signed_in(account(), account(id=OTHER, user="admin@example.com"))
        ended = self.run_it()
        self.assertEqual(ended.outcome, "refused")
        self.assertIn("runs az logout --username admin@example.com", ended.why)
        self.assertEqual(self.asked(), [])
        self.signed_in()
        self.assertIn("nobody is signed in", self.run_it().why)

    def test_one_that_goes_wrong_says_why(self) -> None:
        self.says(repos_list=("", "ERROR: TF200016: no such project\n", 1))
        ended = self.run_it()
        self.assertEqual(ended.outcome, "failed")
        self.assertEqual(ended.why, "ERROR: TF200016: no such project")

    def test_rest_says_whose_tenant_it_goes_by(self) -> None:
        line = f"rest --method GET --url {OWN}/_apis/projects"
        wrong = ("", "ERROR: Unauthorized\n", 1)
        self.says(rest=wrong, repos_list=wrong)
        self.assertEqual(self.run_it(line).why, "ERROR: Unauthorized")
        self.signed_in(account(), account(id=OTHER, tenant=ELSEWHERE))
        self.says(rest=wrong, repos_list=wrong)
        self.assertIn("is in several tenants", self.run_it(line).why)
        self.assertEqual(self.run_it().why, "ERROR: Unauthorized")

    def test_nothing_the_owner_saved_is_looked_at(self) -> None:
        say = "import os, json; print(json.dumps(dict(os.environ)))"
        with mock.patch.object(cli, "program", lambda: [sys.executable, "-c", say]):
            given = json.loads(run._az([], []).text)
        null = "keyring.backends.null.Keyring"
        self.assertEqual(given["PYTHON_KEYRING_BACKEND"], null)
        for name in ("AZURE_DEVOPS_EXT_CONFIG_DIR", "AZURE_DEVOPS_CACHE_DIR"):
            self.assertEqual(given[name], tempfile.gettempdir())
        self.assertEqual(given["AZURE_CORE_COLLECT_TELEMETRY"], "no")


class TheTest(WithDevOps):
    def test_it_says_who_where_and_what_it_sees(self) -> None:
        names = [f"Project {number}" for number in range(22)]
        self.says(version=BOTH, devops_project_list=(json.dumps(names), "", 0))
        ended = run.test(SETTINGS)
        self.assertEqual((ended.outcome, ended.why), ("done", None))
        self.assertEqual(
            ended.text,
            "Signed in as reader@example.com\n"
            f"Organization {OWN}\n"
            "Azure CLI 2.88.0, with its extension azure-devops 1.0.11\n"
            f"Projects: {', '.join(names[:20])} and 2 more",
        )
        self.says(version=BOTH, devops_project_list=("[]", "", 0))
        self.assertIn("none that this account may see", run.test(SETTINGS).text)

    def test_with_no_extension_it_says_what_installs_it(self) -> None:
        self.says(version=('["2.88.0", null]', "", 0))
        ended = run.test(SETTINGS)
        self.assertEqual(ended.outcome, "failed")
        self.assertIn("az extension add --name azure-devops", ended.why)
        self.assertEqual(len(self.asked()), 1)

    def test_what_fails_is_said(self) -> None:
        self.says(version=BOTH, devops_project_list=("", "ERROR: no way in", 1))
        ended = run.test(SETTINGS)
        self.assertEqual((ended.outcome, ended.why), ("failed", "ERROR: no way in"))
        self.assertIn(OWN, ended.text)
        self.says(version=("", "ERROR: broken", 1))
        self.assertEqual(run.test(SETTINGS).why, "ERROR: broken")
        self.signed_in()
        self.assertIn("nobody is signed in", run.test(SETTINGS).why)


class WhatThereIs(WithDevOps):
    ME = "rest --method GET --url https://app.vssps.visualstudio.com/_apis/"

    def there_are(self, names: tuple[str, str, int]) -> None:
        me = f"{self.ME}profile/profiles/me?api-version=7.1"
        self.said[me] = ('"me-1"', "", 0)
        self.said[f"{self.ME}accounts?memberId=me-1&api-version=7.1"] = names
        self.write()

    def test_each_organization_comes_with_what_a_connection_needs(self) -> None:
        self.there_are(('["Fabrikam-Data", "contoso"]', "", 0))
        ended = run.find()
        self.assertEqual((ended.outcome, ended.why), ("done", None))
        found = json.loads(ended.text)
        self.assertEqual([one["label"] for one in found], ["contoso", "Fabrikam-Data"])
        self.assertEqual(found[1]["name"], "devops-fabrikam-data")
        for one in found:
            check.check_settings(one["settings"])
            self.assertTrue(NAME.fullmatch(one["name"]))

    def test_the_same_account_written_two_ways_is_one(self) -> None:
        self.signed_in(account(), account(id=OTHER, user="Reader@example.com"))
        self.there_are(('["contoso"]', "", 0))
        self.assertEqual(len(json.loads(run.find().text)), 1)

    def test_with_nothing_to_give_it_says_why(self) -> None:
        self.there_are(("null", "", 0))
        self.assertIn("belongs to no organization", run.find().why)
        self.said[f"{self.ME}profile/profiles/me?api-version=7.1"] = ("null", "", 0)
        self.write()
        self.assertIn("did not say who it is", run.find().why)
        self.there_are(("", "", 0))
        ended = run.find()
        self.assertEqual((ended.outcome, ended.text), ("failed", None))
        self.assertIn("belongs to no organization", ended.why)
        self.there_are(("<html>Sign in</html>", "", 0))
        self.assertIn("something else than the organizations", run.find().why)
        self.there_are(("", "ERROR: Unauthorized", 1))
        ended = run.find()
        self.assertEqual((ended.outcome, ended.why), ("failed", "ERROR: Unauthorized"))
        self.signed_in()
        self.assertIn("nobody is signed in", run.find().why)
        self.signed_in(account(), account(id=OTHER, user="b@example.com"))
        self.assertIn("several accounts are signed in", run.find().why)

    def test_one_that_cannot_be_started_is_said(self) -> None:
        there = mock.patch.object(cli, "program", return_value=[str(self.here / "no")])
        with there:
            for ended in (run.find(), run.test(SETTINGS), self.run_it()):
                self.assertEqual(ended.outcome, "failed")
                self.assertIn("the Azure CLI could not be started: ", ended.why)


if __name__ == "__main__":
    unittest.main()
