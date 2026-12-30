"""Azure DevOps runs only the reads on its list, and in its own organization."""

import json
import re
import shlex
import unittest
from pathlib import Path

from base.errors import RefusedError
from base.systems import systems
from systems.devops import check, commands

SETTINGS = {"organization": "Contoso", "signs_in_as": "reader@example.com"}
OWN = "https://dev.azure.com/contoso"
CASES = json.loads(Path(__file__).with_name("cases.json").read_text(encoding="utf-8"))


def command(line: str) -> list[str]:
    return check.command({"args": shlex.split(line), "file": None}, SETTINGS)


class WithCases(unittest.TestCase):
    def refused(self, line: str, said: str) -> None:
        with self.subTest(line), self.assertRaises(RefusedError) as caught:
            command(line)
        if said not in str(caught.exception):
            self.fail(f"{line}: {caught.exception}")


class EachCase(WithCases):
    """Every one is a label and a command."""

    def test_the_reads_are_let_through(self) -> None:
        for label, line in CASES["let_through"]:
            with self.subTest(label):
                request = {"args": shlex.split(line), "file": None}
                self.assertEqual(check.check(request, SETTINGS), "read")

    def test_the_rest_is_refused(self) -> None:
        for label, line in CASES["refused"]:
            with self.subTest(label), self.assertRaises(RefusedError):
                command(line)

    def test_every_command_is_let_through_with_each_option(self) -> None:
        for name, known in commands.LISTS.commands.items():
            if name in ("rest", commands.IMAGES):
                continue
            only = commands.LISTS.only_with.get(name)
            for option, one in known.items():
                args = [
                    *name.split(),
                    option,
                    OWN if one == "--organization" else "one",
                ]
                if only:
                    args = [*args[:-2], "--query", only]
                with self.subTest(name, option=option):
                    check.check({"args": args, "file": None}, SETTINGS)


class TheOrganization(WithCases):
    def test_it_is_added_to_what_takes_one(self) -> None:
        added = ["--organization", OWN, "--detect", "false"]
        self.assertEqual(command("repos list"), ["repos", "list", *added])
        given = ["repos", "list", "--org", "https://dev.azure.com/CONTOSO/"]
        self.assertEqual(command(shlex.join(given)), [*given, "--detect", "false"])

    def test_a_branch_adds_nothing_to_the_address(self) -> None:
        for mark in "&#":
            line = f"repos pr list --source-branch 'a{mark}b'"
            self.refused(line, "write them as %26 and %23")
        command("repos pr list --source-branch a%23b --target-branch main")

    def test_every_command_takes_it(self) -> None:
        for name, known in commands.LISTS.commands.items():
            self.assertEqual("--organization" in known, name != "rest", name)


class Rest(WithCases):
    def test_whose_token_and_the_header_are_added(self) -> None:
        line = f"rest --method GET --url {OWN}/_apis/projects"
        token = ["--resource", commands.AUDIENCE]
        header = ["--headers", "X-TFS-FedAuthRedirect=Suppress"]
        args = shlex.split(line)
        self.assertEqual(command(line), [*args, *token, *header])
        given = [*args, *token]
        self.assertEqual(command(shlex.join(given)), [*given, *header])
        given = [*args, *header]
        self.assertEqual(command(shlex.join(given)), [*given, *token])
        given = [*args, *header, *token]
        self.assertEqual(command(shlex.join(given)), given)

    def test_every_address_is_let_through(self) -> None:
        for kind in commands.ADDRESSES:
            address = f"{OWN}/Example%20Project/_apis/{kind.replace('*', 'one')}"
            with self.subTest(kind):
                command(f"rest --method GET --url {address}")
                self.assertEqual(kind, kind.lower().strip("/"))
            self.refused(f"rest --method GET --url {address}/more/x", "not one of the")

    def test_no_address_is_one_that_brings_a_credential(self) -> None:
        never = re.compile(
            "blobs|trees|attachments|artifacts|serviceendpoint|variablegroups|hooks"
            "|securefiles|tokens?|filecontents|sourceproviders|oauth|keys"
        )
        for kind in commands.ADDRESSES:
            self.assertIsNone(never.search(kind), kind)

    def test_the_parameters_are_written_as_they_are_looked_for(self) -> None:
        for name in commands.PARAMETERS | set(commands.VALUES):
            self.assertEqual(name, name.lower())
        self.assertLessEqual(commands.PATHS, commands.PARAMETERS)
        self.assertFalse(commands.PARAMETERS & set(commands.VALUES))
        for never in ("download", "zipforunix", "includecapabilities"):
            self.assertNotIn(never, commands.PARAMETERS)

    def test_what_is_not_a_name_is_refused(self) -> None:
        for mark in ("%00", "%0A", "%5C", "%23", "%3F", "%2F"):
            url = f"{OWN}/P/_apis/git/repositories/a{mark}b/items"
            self.refused(f"rest --method GET --url {url}", "an address is")


class ARequest(WithCases):
    def test_one_with_nothing_is_refused(self) -> None:
        self.refused("", "no command was given")
        self.refused("az repos list", "leave az out")
        self.refused("boards query --wiql 'a\nb'", "a control character")


class TheList(WithCases):
    def test_no_option_opens_a_browser_nor_looks_elsewhere(self) -> None:
        never = {"--open", "--detect", "--include-capabilities", "--cmd", "--debug"}
        for name, known in commands.LISTS.commands.items():
            self.assertFalse(never & set(known), name)

    def test_what_was_left_out_is_refused_and_says_why(self) -> None:
        self.assertEqual(
            set(commands.LISTS.left_out) & set(commands.LISTS.commands), set()
        )
        for name, why in commands.LISTS.left_out.items():
            self.refused(name, why)

    def test_the_page_shows_every_command(self) -> None:
        devops = systems()["devops"]
        self.assertEqual(devops.commands, commands.LISTS.reads)
        listed = [name for line in commands.LISTS.reads.values() for name in line]
        self.assertEqual(len(listed), len(commands.LISTS.commands))
        self.assertFalse(devops.environment)


class TheSettings(unittest.TestCase):
    def test_those_of_a_connection_pass(self) -> None:
        for name in ("contoso", "C", "Contoso-Data-2"):
            check.check_settings({**SETTINGS, "organization": name})

    def test_one_with_a_mistake_says_which(self) -> None:
        for key, given in (
            ("organization", "https://dev.azure.com/contoso"),
            ("organization", "contoso/"),
            ("organization", "con toso"),
            ("organization", "contoso-"),
            ("organization", ""),
            ("organization", ".."),
            ("organization", "contosé"),
            ("signs_in_as", "reader"),
        ):
            with self.subTest(given), self.assertRaisesRegex(ValueError, key):
                check.check_settings({**SETTINGS, key: given})


if __name__ == "__main__":
    unittest.main()
