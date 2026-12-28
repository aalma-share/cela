"""Jira takes a JQL, or an address that only reads: the cases say which."""

import json
import unittest
import urllib.parse
from pathlib import Path

from base.errors import RefusedError
from systems.jira import check

CASES = json.loads(Path(__file__).with_name("cases.json").read_text(encoding="utf-8"))
SETTINGS = {"address": "https://jira.example.com/jira"}


def asked(*args: str) -> dict[str, object]:
    return {"args": list(args), "file": None}


class Reads(unittest.TestCase):
    def test_what_only_reads_goes_through(self) -> None:
        for label, given, goes in CASES["let_through"]:
            with self.subTest(label):
                self.assertEqual(check.check(asked(given), SETTINGS), "read")
                found = check.read(asked(given))
                quote = urllib.parse.quote
                query = urllib.parse.urlencode(found.query, quote_via=quote)
                self.assertEqual(found.path + (query and f"?{query}"), goes)
                self.assertEqual(found.fields, ())

    def test_the_rest_is_refused_with_a_reason(self) -> None:
        for label, given, *more in CASES["refused"]:
            with self.subTest(label), self.assertRaises(RefusedError) as caught:
                check.check(asked(given, *(more[0] if more else [])), SETTINGS)
            self.assertTrue(str(caught.exception))

    def test_a_jql_goes_whole_with_how_much_of_it(self) -> None:
        jql = 'project = ABC AND summary ~ "a & b" ORDER BY updated DESC'
        found = check.read(asked(jql))
        self.assertEqual(found.path, "/rest/api/2/search")
        self.assertEqual(found.fields, check.FIELDS)
        fields = ",".join(check.FIELDS)
        self.assertEqual(
            found.query,
            [("jql", jql), ("startAt", "0"), ("maxResults", "50"), ("fields", fields)],
        )
        more = ("--fields", "summary,customfield_10010", "--rows", "7", "--start", "50")
        found = check.read(asked(jql, *more))
        self.assertEqual(found.fields, ("summary", "customfield_10010"))
        self.assertEqual(dict(found.query)["maxResults"], "7")
        self.assertEqual(dict(found.query)["startAt"], "50")

    def test_an_address_is_encrypted_and_says_nothing_else(self) -> None:
        for good in (
            "https://jira.example.com",
            "https://jira.example.com/",
            "https://jira.example.com:8443/jira",
            "https://10.0.0.1/a/jira",
        ):
            with self.subTest(good):
                check.check_settings({"address": good})
        for odd in (
            "http://jira.example.com/jira",
            "jira.example.com/jira",
            "https://a:b@jira.example.com/jira",
            "https://jira.example.com/jira?x=1",
            "https://jira.example.com/jira#x",
            "https://jira.example.com//jira",
            "https://jira.example.com/ji ra",
            "https://jira.example.com/jira\n",
            "https://",
            "https://jira.example.com/browse/ABC-1",
            "https://jira.example.com/../x",
            "https://one.atlassian.net",
            "https://one.atlassian.net:443",
            "https://jira.example.com/./x",
        ):
            with self.subTest(odd), self.assertRaises(ValueError):
                check.check_settings({"address": odd})

    def test_a_token_is_of_one_jira(self) -> None:
        for given in (
            "https://jira.example.com/jira",
            "https://jira.example.com/jira/",
        ):
            of, whose = check.login({"address": given})
            self.assertEqual(of, "jira/jira.example.com/jira")
            self.assertEqual(whose, "jira.example.com/jira")


if __name__ == "__main__":
    unittest.main()
