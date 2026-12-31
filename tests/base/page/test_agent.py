"""What the page shows and changes of the permissions of a repository's agent."""

import json
import os
import sys
import unittest
from pathlib import Path
from typing import Any

from base.config import ConfigError
from base.errors import CelaError
from base.files import ChangedError
from base.page import agent
from base.systems import systems
from tests.machine import Machine

SSH = ["ssh.exe", "scp.exe", "sftp.exe"]
SSH_RULES = [
    rule
    for name in ("ssh", "scp", "sftp")
    for rule in (f"Bash({name} *)", f"PowerShell({name} *)", f"Bash({name}.exe *)")
]
FILE = """{
  "permissions": {
    "allow": ["Bash(cela ask *)", "PowerShell(cela ask *)"],
    "deny": [
      "Bash(az *)", "PowerShell(az *)",
      "Bash(git * push *)", "Read(**/.env)"
    ],
    "additionalDirectories": ["../other"]
  },
  "env": {"API_TOKEN": "a-secret-value"},
  "hooks": {"PreToolUse": [{"command": "run --with a-secret-value"}]}
}
"""


class ARepository(Machine):
    def setUp(self) -> None:
        super().setUp()
        self.home = self.here.root.parent
        self.repository = self.home / "repos" / "etl"
        self.file = self.repository / ".claude" / "settings.json"
        self.file.parent.mkdir(parents=True)
        self.write(FILE)
        agent.name(self.here, str(self.repository), forget=False)

    def write(self, text: str, path: Path | None = None) -> None:
        path = path or self.file
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(text.encode("utf-8"))

    def deny(self, *rules: str, path: Path | None = None) -> None:
        self.write(json.dumps({"permissions": {"deny": rules}}), path)

    def text(self) -> str:
        return self.file.read_bytes().decode("utf-8")

    def shown(self, *connected: str) -> dict[str, Any]:
        view = agent.shown(self.here, connected)
        self.assertIsNone(view["why"])
        return json.loads(json.dumps(view["repositories"][0]))

    def set(self, kind: str) -> dict[str, Any]:
        return next(x for x in self.shown(kind)["sets"] if kind in x["types"])

    def change(self, **given: Any) -> dict[str, Any]:
        return agent.change(
            self.here, {"repository": str(self.repository), "list": "deny", **given}
        )

    def save(self, **given: Any) -> dict[str, Any]:
        mark = self.change(**given)["mark"]
        return self.change(**given, mark=mark, save=True)


class WhatItShows(ARepository):
    def test_each_list_has_its_rules_and_both_shells_are_one_row(self) -> None:
        rules = self.shown()["rules"]
        self.assertEqual(
            [(x["text"], x["in"]) for x in rules["deny"]],
            [
                ("az *", ["Git Bash", "PowerShell"]),
                ("git * push *", ["Git Bash"]),
                ("Read(**/.env)", []),
            ],
        )
        self.assertEqual(rules["deny"][0]["rules"], ["Bash(az *)", "PowerShell(az *)"])
        self.assertEqual(rules["ask"], [])
        self.assertEqual(len(rules["allow"]), 1)

    def test_no_value_of_the_rest_of_the_file_is_given(self) -> None:
        shown = self.shown("linux")
        self.assertEqual(shown["variables"], ["API_TOKEN"])
        self.assertEqual((shown["hooks"], shown["folders"]), (["PreToolUse"], 1))
        for given in ({"programs": SSH}, {"rules": ["Bash(az *)"]}):
            shown = [shown, self.change(**given)]
        self.assertNotIn("a-secret-value", json.dumps(shown))

    def test_no_value_is_in_what_it_says_of_a_mistake(self) -> None:
        for text in (FILE[:-3], FILE.replace('"a-secret-value"}', '"a-secret-value"')):
            self.write(text)
            shown = self.shown("linux")
            self.assertEqual(len(shown["whys"]), 1)
            self.assertNotIn("a-secret-value", json.dumps(shown))

    def test_the_other_two_files_count_and_cannot_be_changed(self) -> None:
        self.write("{}")
        long = "Bash(run " + "x" * 300 + ")"
        local = self.file.with_name("settings.local.json")
        self.write(json.dumps({"permissions": {"allow": [long]}}), local)
        self.deny(*SSH_RULES, path=self.home / ".claude" / "settings.json")
        [row] = self.shown()["rules"]["allow"]
        self.assertEqual((row["of"], row["rules"]), ("local", []))
        self.assertLess(len(row["text"]), 110)
        there = self.set("linux")
        self.assertEqual((there["state"], there["rules"]), ("blocked", []))
        with self.assertRaisesRegex(CelaError, "does not say that"):
            self.change(rules=[SSH_RULES[0]])

    def test_only_the_programs_of_the_types_there_are(self) -> None:
        def programs(*kinds: str) -> list[list[str]]:
            return [x["programs"] for x in self.shown(*kinds)["sets"]]

        self.assertEqual(programs(), [list(agent.OWN)])
        self.assertEqual(programs("jira"), [list(agent.OWN)])
        both = self.shown("devops", "azure", "azure")["sets"]
        self.assertEqual([x["types"] for x in both], [["azure", "devops"], []])

    def test_the_mode_of_each_file_is_shown(self) -> None:
        mode = json.dumps({"permissions": {"defaultMode": "bypassPermissions"}})
        self.write(mode, self.file.with_name("settings.local.json"))
        wanted = [{"mode": "bypassPermissions", "of": "local"}]
        self.assertEqual(self.shown()["modes"], wanted)

    def test_a_repository_that_went_away_says_so(self) -> None:
        self.file.unlink()
        self.file.parent.rmdir()
        self.assertEqual(self.shown()["whys"], [])
        self.repository.rmdir()
        self.assertIn("not there", self.shown()["whys"][0])
        with self.assertRaisesRegex(CelaError, "not there"):
            self.change(programs=SSH)


class WhetherItIsBlocked(ARepository):
    def test_only_with_every_rule_of_every_program(self) -> None:
        self.assertEqual(self.set("linux")["state"], "open")
        self.deny(*SSH_RULES)
        there = self.set("linux")
        self.assertEqual((there["state"], there["rules"]), ("blocked", SSH_RULES))
        for left in SSH_RULES:
            with self.subTest(left):
                self.deny(*(rule for rule in SSH_RULES if rule != left))
                there = self.set("linux")
                self.assertEqual((there["state"], there["missing"]), ("part", [left]))

    def test_a_rule_that_refuses_more_counts_too(self) -> None:
        for rules in (
            ["Bash", "PowerShell"],
            ["Bash(*)", "PowerShell(*)"],
            ["Bash(az:*)", "PowerShell(AZ *)", "Bash(az.cmd:*)"],
            ["Bash(az*)", "PowerShell(az*)", "Bash(az.cmd *)"],
        ):
            with self.subTest(rules):
                self.deny(*rules)
                self.assertEqual(self.set("azure")["state"], "blocked")

    def test_one_that_refuses_less_does_not(self) -> None:
        for rule in (
            "Bash(az)",
            "Bash(az group *)",
            "Bash(AZ *)",
            "Bash(* az *)",
            "Bash(azcopy *)",
            "Read(az *)",
            "bash(az *)",
            "powershell(az *)",
            "powershell",
        ):
            with self.subTest(rule):
                self.deny(rule)
                self.assertEqual(self.set("azure")["state"], "open")

    def test_with_a_file_that_cannot_be_read_it_is_not_known(self) -> None:
        self.write("{", self.file.with_name("settings.local.json"))
        self.assertEqual(self.set("linux")["state"], "unknown")
        # A refusal of one file is undone by none.
        self.deny(*SSH_RULES)
        self.assertEqual(self.set("linux")["state"], "blocked")


class WhatItChanges(ARepository):
    def test_it_is_seen_before_and_nothing_is_written_until_it_is_saved(self) -> None:
        shown = self.change(programs=SSH)
        self.assertEqual(self.text(), FILE)
        self.assertEqual((shown["added"], shown["removed"]), (SSH_RULES, []))
        self.assertEqual(shown["before"], ["Bash(git * push *)", "Read(**/.env)"])
        self.save(programs=SSH)
        lines = "".join(f',\n      "{rule}"' for rule in SSH_RULES)
        end = '"Read(**/.env)"'
        self.assertEqual(self.text(), FILE.replace(end, end + lines))
        self.assertEqual(self.set("linux")["state"], "blocked")
        self.save(rules=self.set("linux")["rules"])
        self.assertEqual(self.text(), FILE)

    def test_only_what_is_missing_is_added(self) -> None:
        self.assertEqual(self.change(programs=["az.cmd"])["added"], ["Bash(az.cmd *)"])
        self.save(programs=["az.cmd"])
        with self.assertRaisesRegex(CelaError, "says that already"):
            self.change(programs=["az.cmd"])

    def test_a_repository_with_no_file_gets_one(self) -> None:
        self.file.unlink()
        self.file.parent.rmdir()
        self.save(programs=list(agent.OWN))
        self.assertEqual(len(json.loads(self.text())["permissions"]["deny"]), 16)

    def test_a_command_of_the_owners_goes_to_the_list_they_chose(self) -> None:
        self.save(command=" git push ", list="ask")
        wanted = ["Bash(git push *)", "PowerShell(git push *)"]
        self.assertEqual(json.loads(self.text())["permissions"]["ask"], wanted)

    def test_what_is_no_command_is_refused(self) -> None:
        for command in ("", " ", "a\nb", "a)", "(a", "a *", "a:", 5, None, "x" * 201):
            with self.subTest(command), self.assertRaises(CelaError):
                self.change(command=command)
        for given in (
            {"programs": ["ssh.exe"]},
            {"programs": "ssh"},
            {"programs": ["rm.exe"]},
            {"rules": []},
            {"rules": "Bash(az *)"},
            {"command": "a", "list": "env"},
            {"command": "a", "repository": str(self.home)},
        ):
            with self.subTest(given), self.assertRaises(CelaError):
                self.change(**given)
        self.assertEqual(self.text(), FILE)

    def test_a_removal_shows_what_would_then_run_without_a_question(self) -> None:
        local = self.file.with_name("settings.local.json")
        rules = ["Bash(az group list)", "Bash(azcopy *)", "PowerShell(az group list)"]
        rules += ["Read(**)", "mcp__db"]
        self.write(json.dumps({"permissions": {"allow": rules}}), local)
        shown = self.change(rules=["Bash(az *)"])
        self.assertEqual(
            shown["allows"], [{"text": "Bash(az group list)", "of": "local"}]
        )
        for which, held, lets in (
            ("deny", "Bash(az *)", "Bash"),
            ("deny", "Bash(az *)", "Bash(*)"),
            ("deny", "Bash(az *)", "Bash(a*)"),
            ("deny", "Bash(az *)", "Bash(az.cmd *)"),
            ("deny", "Bash(az *)", "Bash(* --help)"),
            ("deny", "PowerShell(az *)", "PowerShell(AZ:*)"),
            ("ask", "Bash(git push *)", "Bash(git*)"),
            ("deny", "Bash(* push *)", "Bash(git *)"),
            ("deny", "Bash", "Bash(rm *)"),
            ("deny", "Read(**/.env)", "Read(**)"),
            ("deny", "mcp__db__drop", "mcp__db"),
            ("deny", "PowerShell(rm *)", "PowerShell(Remove-Item *)"),
            ("deny", "PowerShell(Remove-Item *)", "PowerShell(rm *)"),
            ("deny", "PowerShell(del *)", "PowerShell(rm *)"),
            ("deny", "*", "Bash(npm *)"),
            ("deny", "B*", "Bash(npm *)"),
            ("deny", "Bash(run_in_background:true)", "Bash(npm *)"),
            ("deny", "Edit(~/cela/**)", "Write"),
        ):
            with self.subTest(held=held, lets=lets):
                self.write(json.dumps({"permissions": {which: [held]}}))
                self.write(json.dumps({"permissions": {"allow": [lets]}}), local)
                [shown] = self.change(rules=[held], list=which)["allows"]
                self.assertEqual(shown["text"], lets)
        for held, lets in (
            ("PowerShell(az *)", "PowerShell(cela ask *)"),
            ("Bash(az *)", "Bash(cela ask *)"),
        ):
            self.write(json.dumps({"permissions": {"deny": [held], "allow": [lets]}}))
            self.write("{}", local)
            self.assertEqual(self.change(rules=[held])["allows"], [])
        # What only takes a right away has nothing to tell.
        self.write(json.dumps({"permissions": {"allow": ["Bash(a *)", "Bash"]}}))
        shown = self.change(rules=["Bash(a *)"], list="allow")
        self.assertEqual(shown["allows"], [])

    def test_a_file_changed_meanwhile_is_left_as_it_is(self) -> None:
        mark = self.change(programs=SSH)["mark"]
        changed = FILE.replace("other", "another")
        self.write(changed)
        for given in ({"mark": mark}, {}, {"mark": ""}):
            with self.subTest(given), self.assertRaises(ChangedError):
                self.change(programs=SSH, save=True, **given)
        self.assertEqual(self.text(), changed)

    def test_one_with_a_mistake_is_never_written(self) -> None:
        for text in (
            "",
            "[]",
            "{",
            FILE + "}",
            '{"a": 1, "a": 2}',
            '{"a": NaN}',
            '{"permissions": []}',
            '{"permissions": {"deny": "Bash"}}',
            '{"permissions": {"deny": [1]}}',
            '{"permissions": {"defaultMode": "never"}}',
            '{"permissions": {"defaultMode": 7}}',
            '{"permissions": {"disableBypassPermissionsMode": "x"}}',
            '{"permissions": {"additionalDirectories": "x"}}',
            '{"permissions": {"additionalDirectories": [5]}}',
            '// a note\n{"permissions": {}}',
        ):
            with self.subTest(text):
                self.write(text)
                self.assertEqual(len(self.shown()["whys"]), 1)
                self.assertFalse(self.shown()["changes"])
                with self.assertRaisesRegex(CelaError, "was not changed"):
                    self.change(programs=SSH, save=True, mark="")
                self.assertEqual(self.text(), text)

    def test_what_begins_with_a_mark_of_order_keeps_it(self) -> None:
        self.write("\ufeff" + FILE)
        self.save(programs=SSH)
        self.save(rules=SSH_RULES)
        self.assertEqual(self.text(), "\ufeff" + FILE)

    @unittest.skipIf(sys.platform == "win32", "a link needs an administrator there")
    def test_a_link_is_not_followed(self) -> None:
        other = self.home / "other"
        self.file.parent.rename(other)
        os.symlink(other, self.file.parent)
        with self.assertRaisesRegex(CelaError, "link"):
            self.change(programs=SSH)


class TheRepositories(ARepository):
    def test_they_are_added_once_and_taken_out(self) -> None:
        second = self.home / "repos" / 'the "second" one'
        if sys.platform == "win32":
            second = self.home / "repos" / "the second one"
        second.mkdir()
        agent.name(self.here, f' "{second}" ', forget=False)
        self.assertEqual(agent.repositories(self.here), [self.repository, second])
        with self.assertRaisesRegex(CelaError, "already"):
            agent.name(self.here, str(second / ".." / second.name), forget=False)
        agent.name(self.here, str(self.repository), forget=True)
        self.assertEqual(agent.repositories(self.here), [second])
        self.assertEqual(self.text(), FILE)

    def test_what_is_no_repository_is_refused(self) -> None:
        for folder in ("", "repos/etl", str(self.home), str(self.home / "none")):
            with self.subTest(folder), self.assertRaises(CelaError):
                agent.name(self.here, folder, forget=False)
        self.assertEqual(agent.repositories(self.here), [self.repository])

    def test_a_mistake_in_their_file_is_said_and_it_is_left(self) -> None:
        for text in ("repositories = 5", "repositories = [", "repositories = [5]"):
            with self.subTest(text):
                self.here.agents_file.write_text(text, encoding="utf-8")
                self.assertIn("mistake", agent.shown(self.here, [])["why"])
                self.assertEqual(len(agent.watched(self.here)), 1)
                with self.assertRaises(ConfigError):
                    agent.name(self.here, str(self.repository), forget=False)
                left = self.here.agents_file.read_text(encoding="utf-8")
                self.assertEqual(left, text)


class TheTypes(unittest.TestCase):
    def test_those_that_share_a_program_share_them_all(self) -> None:
        sets = {each.programs for each in systems().values()}
        programs = [program for each in sets for program in each]
        self.assertEqual(len(programs), len(set(programs)))
