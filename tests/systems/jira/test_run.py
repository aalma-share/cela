"""A read of Jira, against one of the test's own on this machine."""

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from unittest import mock

from base import passwords, ran
from base.systems import Outcome
from systems.jira import run
from systems.sql import answer

TOKEN = "a+token/of=theirs"
ISSUES = [
    {
        "key": "ABC-1",
        "fields": {
            "summary": "a | b",
            "status": {"name": "Open", "id": "1"},
            "assignee": {"name": "u1", "displayName": "Someone"},
            "labels": ["x", "y"],
            "customfield_1": {"value": "A", "child": {"value": "B"}},
            "customfield_2": {"total": 3},
        },
    },
    {"key": "ABC-2", "fields": {"summary": "c", "assignee": None}},
]


class Jira(BaseHTTPRequestHandler):
    """Answers each path with what the test left for it, and writes down what came."""

    def do_GET(self) -> None:
        self.server.came.append((self.command, self.path, dict(self.headers)))
        path = self.path.partition("?")[0]
        status, body, headers = self.server.answers.get(path, (404, {}, {}))
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        sent = {"Content-Type": "application/json;charset=UTF-8"} | headers
        for name, value in sent.items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_: Any) -> None:
        pass


class Reads(unittest.TestCase):
    def setUp(self) -> None:
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Jira)
        self.server.came, self.server.answers = [], {}
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        port = self.server.server_port
        self.settings = {"address": f"http://127.0.0.1:{port}/jira"}
        # check.py lets no address go with no encryption, and this one has none.
        whose = ("jira/here/jira", "here/jira")
        self.enterContext(mock.patch.object(run, "login", return_value=whose))
        kept = mock.patch.object(passwords, "kept", return_value=f"{TOKEN}\n")
        self.kept = self.enterContext(kept)

    def ask(self, *args: str) -> Outcome:
        return run.run({"args": list(args), "file": None}, self.settings, "read")

    def answers(self, path: str, body: Any, status: int = 200, **headers: str) -> None:
        headers = {"X_AUSERNAME": "u1"} | headers
        named = {name.replace("_", "-"): value for name, value in headers.items()}
        self.server.answers[f"/jira{path}"] = (status, body, named)

    def test_what_ran_is_the_get_as_it_was_with_no_token(self) -> None:
        self.answers("/rest/api/2/issue/ABC-1", ISSUES[0])
        ran.taken()
        self.ask("/rest/api/2/issue/ABC-1?fields=summary,status")
        [line] = ran.taken()
        [(_, path, headers)] = self.server.came
        first, *rest = line["command"].splitlines()
        host = self.settings["address"].removesuffix("/jira")
        self.assertEqual((first, line["exit"]), (f"GET {host}{path}", 0))
        shown = dict(x.split(": ") for x in rest)
        self.assertEqual(shown.pop("Authorization"), "Bearer ***")
        came = {name.lower(): value for name, value in headers.items()}
        self.assertTrue(came.pop("authorization"))
        self.assertEqual({name.lower(): x for name, x in shown.items()}, came)

    def test_it_asks_once_with_the_token_and_changes_nothing(self) -> None:
        self.answers("/rest/api/2/issue/ABC-1", ISSUES[0])
        outcome = self.ask("/rest/api/2/issue/ABC-1?fields=summary,status")
        self.assertEqual(json.loads(outcome.text), ISSUES[0])
        self.assertEqual((outcome.outcome, outcome.why), ("done", None))
        [(method, path, headers)] = self.server.came
        self.assertEqual(method, "GET")
        self.assertEqual(path, "/jira/rest/api/2/issue/ABC-1?fields=summary%2Cstatus")
        self.assertEqual(headers["Authorization"], f"Bearer {TOKEN}")
        self.assertNotIn("Content-Length", headers)

    def test_a_search_comes_as_one_line_for_each_ticket(self) -> None:
        found = {"issues": ISSUES, "total": 9, "startAt": 4}
        self.answers("/rest/api/2/search", found)
        fields = "summary,status,assignee,labels,customfield_1,customfield_2"
        outcome = self.ask("a = b", "--fields", fields, "--start", "4")
        self.assertEqual(
            outcome.text.splitlines(),
            [
                f"key | {fields.replace(',', ' | ')}",
                "---",
                'ABC-1 | a \\| b | Open | Someone | x, y | A / B | {"total": 3}',
                "ABC-2 | c | NULL | NULL | NULL | NULL | NULL",
            ],
        )
        self.assertEqual(outcome.rows, 2)
        self.assertEqual(outcome.why, "2 of 9 tickets: --start 6 brings the next ones")
        self.answers("/rest/api/2/search", {"issues": [], "total": 0})
        outcome = self.ask("a = b")
        self.assertEqual(
            (outcome.outcome, outcome.why, outcome.rows), ("done", None, 0)
        )

    def test_a_field_that_jira_did_not_give_is_said(self) -> None:
        self.answers("/rest/api/2/search", {"issues": ISSUES, "total": 2})
        outcome = self.ask("a = b", "--fields", "key,summary,sumary,labels")
        self.assertEqual(
            outcome.text.splitlines()[3], "ABC-2 | ABC-2 | c | NULL | NULL"
        )
        self.assertIn("Jira gave no sumary in any of them", outcome.why)
        # As Jira gives a ticket of which no field was asked for.
        bare = [{"key": "ABC-1", "id": "10"}]
        self.answers("/rest/api/2/search", {"issues": bare, "total": 1})
        outcome = self.ask("a = b", "--fields", "id,key")
        self.assertEqual(outcome.text.splitlines()[2], "ABC-1 | 10 | ABC-1")
        self.assertEqual(outcome.why, None)

    def test_one_cut_by_its_size_says_how_to_go_on(self) -> None:
        # As if an answer had room for less, so that filling it takes no time.
        self.enterContext(mock.patch.object(answer, "MAX_BYTES", 960 * 1024))
        one = {"key": "ABC-1", "fields": {"summary": "x" * 100_000}}
        self.answers("/rest/api/2/search", {"issues": [one] * 200, "total": 900})
        outcome = self.ask("a = b", "--fields", "summary", "--start", "100")
        more = f"--start {100 + outcome.rows} brings the next ones"
        self.assertIn(f"only the first {outcome.rows} rows, since", outcome.why)
        self.assertIn(f"{outcome.rows} of 900 tickets", outcome.why)
        self.assertIn(more, outcome.why)
        one["fields"]["summary"] *= 30
        self.answers("/rest/api/2/search", {"issues": [one] * 2, "total": 2})
        outcome = self.ask("a = b", "--fields", "summary")
        self.assertIn("only the beginning of one row", outcome.why)
        self.assertIn("--start 1 brings", outcome.why)

    def test_what_jira_warns_of_is_said(self) -> None:
        none = {"issues": [], "total": 0, "warningMessages": ["No user 'x' exists"]}
        self.answers("/rest/api/2/search", none)
        self.assertEqual(self.ask("assignee = x").why, "No user 'x' exists")

    def test_none_that_far_is_said(self) -> None:
        self.answers("/rest/api/2/search", {"issues": [], "total": 10})
        outcome = self.ask("a = b", "--start", "50")
        self.assertEqual(outcome.why, "none after 50, of 10 tickets")

    def test_a_long_answer_says_that_it_is_cut(self) -> None:
        self.enterContext(mock.patch.object(answer, "MAX_BYTES", 960 * 1024))
        self.answers("/rest/api/2/project", [{"key": "A" * 1000}] * 5000)
        outcome = self.ask("/rest/api/2/project")
        self.assertIn("only its beginning", outcome.why)
        self.assertGreater(len(outcome.text), 1000)
        self.answers("/rest/api/2/field", {"value": "x" * 9_000_000})
        self.assertGreater(len(self.ask("/rest/api/2/field").text), 900_000)

    def test_it_follows_no_redirect(self) -> None:
        self.answers("/rest/api/2/field", {}, 302, Location="/jira/rest/api/2/myself")
        self.assertIn("is not followed", self.ask("/rest/api/2/field").why)
        self.assertEqual(len(self.server.came), 1)

    def test_an_answer_as_to_anybody_is_not_taken_for_one(self) -> None:
        nothing = {"issues": [], "total": 0}
        self.answers("/rest/api/2/search", nothing, X_AUSERNAME="anonymous")
        outcome = self.ask("a = b")
        self.assertEqual(outcome.outcome, "failed")
        self.assertIn("did not take the token", outcome.why)

    def test_neither_is_an_error_as_to_anybody(self) -> None:
        # To nobody in particular, a project that is there does not exist.
        wrong = {"errorMessages": ["The value 'ABC' does not exist"]}
        for status in (400, 403, 404):
            with self.subTest(status):
                self.answers(
                    "/rest/api/2/search", wrong, status, X_AUSERNAME="anonymous"
                )
                self.assertIn("did not take the token", self.ask("a = b").why)
                del self.server.answers["/jira/rest/api/2/search"][2]["X-AUSERNAME"]
                self.answers("/rest/api/2/myself", {}, 401)
                self.assertIn("did not take the token", self.ask("a = b").why)
                self.answers("/rest/api/2/myself", {"name": "u1"})
                self.assertIn("'ABC' does not exist", self.ask("a = b").why)

    def test_an_answer_cut_on_its_way_is_said(self) -> None:
        cut = {"Transfer_Encoding": "chunked"}
        self.answers("/rest/api/2/field", b"ff\r\n{", **cut)
        self.assertIn("cut or damaged", self.ask("/rest/api/2/field").why)

    def test_one_that_does_not_say_to_whom_is_asked_who_it_is(self) -> None:
        nothing = {"issues": [], "total": 0}
        self.answers("/rest/api/2/search", nothing)
        del self.server.answers["/jira/rest/api/2/search"][2]["X-AUSERNAME"]
        self.answers("/rest/api/2/myself", {}, 401)
        self.assertIn("did not take the token", self.ask("a = b").why)
        self.answers("/rest/api/2/myself", {"name": "u1"})
        del self.server.answers["/jira/rest/api/2/myself"][2]["X-AUSERNAME"]
        self.assertEqual(self.ask("a = b").outcome, "done")

    def test_too_long_a_search_is_said(self) -> None:
        self.answers("/rest/api/2/search", b"", 400, Content_Type="text/html")
        self.assertIn("too long for Jira", self.ask(f"key in ({'ABC-1,' * 900}Z)").why)
        self.assertIn("answered 400", self.ask("a = b").why)

    def test_what_went_wrong_comes_in_words(self) -> None:
        wrong = {"errorMessages": ["No field x"], "errors": {"y": "not\n that"}}
        html = {"Content_Type": "text/html;charset=UTF-8"}
        for (body, status, headers), why in (
            ((wrong, 400, {}), "Jira answered 400: No field x not that"),
            (({"message": "none"}, 404, {}), "Jira answered 404: none"),
            ((b"<html>", 503, html), "Jira answered 503"),
            (([], 403, {}), "Jira answered 403"),
            ((wrong, 401, {}), "with Token…"),
            (({}, 429, {"Retry_After": "30"}), "ask again in 30 seconds"),
            (({}, 429, {}), "wants a pause"),
            ((b"<html>", 200, html), "maybe to sign in"),
            ((b"PK", 200, {"Content_Type": "application/zip"}), "there is a file"),
            ((b"{", 200, {}), "could not be read"),
            ((b"[" * 200_000, 200, {}), "could not be read"),
            ((b"", 200, {}), "answered with nothing"),
            (({"errorMessage": "gone"}, 404, {}), "Jira answered 404: gone"),
        ):
            with self.subTest(why):
                self.answers("/rest/api/2/field", body, status, **headers)
                outcome = self.ask("/rest/api/2/field")
                self.assertEqual(outcome.outcome, "failed")
                self.assertIn(why, outcome.why)
                self.assertNotIn(TOKEN, outcome.why)
        for found in ({"issues": [{}], "total": 1}, {"issues": [], "total": None}):
            self.answers("/rest/api/2/search", found)
            self.assertIn("is not a list of tickets", self.ask("a = b").why)

    def test_with_no_token_nothing_is_asked(self) -> None:
        for kept, why in ((None, "not kept"), ("two\nlines", "not a token")):
            self.kept.return_value = kept
            outcome = self.ask("a = b")
            self.assertIn(why, outcome.why)
            self.assertNotIn("lines", outcome.why)
        self.assertEqual(self.server.came, [])

    def test_a_server_that_is_not_there_is_said(self) -> None:
        self.settings = {"address": "http://127.0.0.1:1/jira"}
        self.assertIn("Jira was not reached", self.ask("a = b").why)

    def test_the_test_says_whose_token_it_is(self) -> None:
        self.answers("/rest/api/2/myself", {"name": "u1", "displayName": "Someone"})
        self.answers("/rest/api/2/serverInfo", {"version": "9.12.4"})
        said = run.test(self.settings)
        self.assertEqual(said.text, "Signed in as Someone (u1)\nJira 9.12.4, Server")
        self.answers("/rest/api/2/myself", ["something else"])
        self.assertIn("is not a Jira", run.test(self.settings).why)


if __name__ == "__main__":
    unittest.main()
