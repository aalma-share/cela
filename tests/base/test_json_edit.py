"""A list of a JSON file changes, and every other letter of the file stays."""

import json
import unittest

from base import json_edit

DENY = ("permissions", "deny")

ONE_EACH = """{
  "permissions": {
    "deny": [
      "Bash(az *)",
      "PowerShell(az *)"
    ]
  },
  "env": { "A": "b" }
}
"""

SEVERAL_IN_A_LINE = """{
    "permissions": {
        "allow": [
            "Bash(cela list *)", "PowerShell(cela list *)",
            "Bash(cela ask *)", "PowerShell(cela ask *)"
        ]
    }
}"""


class Adding(unittest.TestCase):
    def test_each_goes_in_a_line_of_its_own_after_the_last(self) -> None:
        wanted = ONE_EACH.replace(
            '"PowerShell(az *)"', '"PowerShell(az *)",\n      "x",\n      "y"'
        )
        self.assertEqual(json_edit.add(ONE_EACH, DENY, ["x", "y"]), wanted)

    def test_with_several_in_a_line_those_lines_stay(self) -> None:
        wanted = SEVERAL_IN_A_LINE.replace(
            '"PowerShell(cela ask *)"', '"PowerShell(cela ask *)",\n            "x"'
        )
        keys = ("permissions", "allow")
        self.assertEqual(json_edit.add(SEVERAL_IN_A_LINE, keys, ["x"]), wanted)

    def test_a_list_that_is_missing_is_made_as_the_file_is_laid_out(self) -> None:
        new = json_edit.add(SEVERAL_IN_A_LINE, DENY, ["x", "y"])
        end = (
            '        ],\n        "deny": [\n            "x",\n            "y"\n'
            "        ]\n    }\n}"
        )
        self.assertTrue(new.endswith(end), new)
        self.assertTrue(new.startswith(SEVERAL_IN_A_LINE[:-16]))

    def test_a_file_that_says_nothing(self) -> None:
        for text in ("{}\n", "{ }\n", "{\n}\n"):
            with self.subTest(text):
                wanted = json.dumps({"permissions": {"deny": ["x"]}}, indent=2) + "\n"
                self.assertEqual(json_edit.add(text, DENY, ["x"]), wanted)

    def test_an_empty_list_is_opened(self) -> None:
        text = '{\n  "permissions": {\n    "deny": []\n  }\n}\n'
        wanted = json.dumps({"permissions": {"deny": ["x"]}}, indent=2) + "\n"
        self.assertEqual(json_edit.add(text, DENY, ["x"]), wanted)

    def test_a_file_in_one_line_stays_in_one(self) -> None:
        text = '{"permissions": {"deny": ["a"]}, "b": 1}'
        wanted = '{"permissions": {"deny": ["a", "x"]}, "b": 1}'
        self.assertEqual(json_edit.add(text, DENY, ["x"]), wanted)
        wanted = '{"permissions": {"deny": ["a"], "ask": ["x"]}, "b": 1}'
        self.assertEqual(json_edit.add(text, ("permissions", "ask"), ["x"]), wanted)

    def test_the_line_ends_of_windows_and_the_tabs_stay(self) -> None:
        text = ONE_EACH.replace("  ", "\t").replace("\n", "\r\n")
        new = json_edit.add(text, ("permissions", "ask"), ["ñ"])
        self.assertEqual(new.count("\n"), new.count("\r\n"))
        self.assertIn('\t\t"ask": [\r\n\t\t\t"ñ"\r\n\t\t]\r\n', new)

    def test_what_a_text_says_is_not_taken_for_the_list(self) -> None:
        text = (
            '{\n  "a": "\\"deny\\": [ ] } ,",\n'
            '  "permissions": {"deny": ["] \\" }"]}\n}'
        )
        new = json_edit.add(text, DENY, ["x"])
        self.assertEqual(new, text.replace('}"]', '}", "x"]'))


class Taking(unittest.TestCase):
    def test_any_of_them_leaves_the_others_as_they_were(self) -> None:
        rules = ["a", "b", "c", "d"]
        for text in (
            '{\n  "permissions": {\n    "deny": [\n      "a", "b",\n      "c", "d"\n'
            "    ]\n  }\n}",
            json.dumps({"permissions": {"deny": rules}}, indent=2),
            json.dumps({"permissions": {"deny": rules}}),
        ):
            for some in (["a"], ["b"], ["c"], ["d"], ["a", "b"], ["b", "d"], rules):
                with self.subTest(text=text, some=some):
                    new = json_edit.take(text, DENY, some)
                    left = [rule for rule in rules if rule not in some]
                    self.assertEqual(json.loads(new), {"permissions": {"deny": left}})
                    for line in new.splitlines():
                        self.assertEqual(line, line.rstrip())

    def test_what_was_added_is_taken_out_with_no_trace(self) -> None:
        for text in (ONE_EACH, ONE_EACH.replace("\n", "\r\n")):
            new = json_edit.add(text, DENY, ["x", "y"])
            self.assertEqual(json_edit.take(new, DENY, ["x", "y"]), text)
