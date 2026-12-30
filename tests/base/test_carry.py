"""A request on its way: what is written down, what it is answered, and being cut."""

import json
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

from base import carry
from base.activity import Activity, ActivityError, answer_file
from base.request import Request, new_id
from base.running import alive, settle
from tests import stand_in_system
from tests.machine import Machine, is_gone, now


def a_list() -> Request:
    return Request(new_id(now()), "list", ())


class ARequest(Machine):
    def carry(self, request: Request) -> object:
        return carry.carry(self.here, request, time.monotonic())

    def test_a_list_says_there_is_no_connection(self) -> None:
        asked = a_list()
        answer = self.carry(asked)
        self.assertEqual(answer.outcome, "done")
        self.assertIn("There is no connection yet", answer.text)
        self.assertEqual(self.steps(), ["received", "ended"])
        self.assertEqual(self.answer(asked.id), answer)
        self.assertEqual(self.left(), [])

    def test_each_step_has_what_the_design_says(self) -> None:
        asked = Request(new_id(now()), "ask", ("x",), "dw-prod", "SELECT 'é'", 200)
        self.assertEqual(self.carry(asked).outcome, "refused")
        received, ended = self.lines(asked.id)
        self.assertEqual(received["request"], asked.written())
        self.assertEqual(received["connection"], "dw-prod")
        self.assertEqual(ended["outcome"], "refused")
        self.assertIn("no connection is called dw-prod", ended["why"])
        self.assertGreaterEqual(ended["seconds"], 0)

    def test_a_changed_install_runs_nothing_and_writes_down_why(self) -> None:
        self.connect()
        own = self.install()
        self.assertEqual(self.carry(a_list()).outcome, "done")
        self.here.looked.unlink()
        (own / "README.md").write_text("edited")
        ask = Request(new_id(now()), "ask", ("example.com",), "web-check")
        # What was changed may be what reads the connections.
        broken = mock.patch.object(carry, "read_connections", side_effect=SyntaxError)
        with mock.patch.object(carry.apart, "run") as run, broken:
            for asked in (a_list(), ask):
                answer = self.carry(asked)
                self.assertEqual(answer.outcome, "refused")
                self.assertIn("not as they were published", answer.why)
                self.assertEqual(self.steps(asked.id), ["received", "ended"])
        run.assert_not_called()

    def test_a_request_has_where_to_leave_images_out_of_cela(self) -> None:
        self.connect()
        asked = Request(new_id(now()), "ask", ("a.example.com",), "web-check")
        done = carry.Outcome("done")
        with mock.patch.object(carry.apart, "run", return_value=done) as run:
            self.carry(asked)
        given = run.call_args.args[1]["with"][0]
        self.assertEqual(given["images"], str(self.here.images / asked.id))
        self.assertFalse(self.here.images.is_relative_to(self.here.root))

    def test_a_failure_nothing_foresaw_is_an_answer_that_quotes_nothing(self) -> None:
        with mock.patch.object(carry, "listing", side_effect=KeyError("a secret")):
            answer = self.carry(a_list())
        self.assertEqual(answer.outcome, "failed")
        self.assertIn("unexpected KeyError", answer.why)
        self.assertNotIn("a secret", answer.why)

    def test_nothing_runs_when_a_step_cannot_be_written_down(self) -> None:
        self.connect()
        for step, there in (("received", []), ("started", ["received"])):
            real = Activity.write

            def write(it, taken, *args, real=real, step=step, **more) -> None:
                if taken == step:
                    raise ActivityError("the disk is full")
                real(it, taken, *args, **more)

            asked = Request(new_id(now()), "ask", ("a.example.com",), "web-check")
            with (
                self.subTest(step),
                mock.patch.object(Activity, "write", write),
                mock.patch("base.apart._START", stand_in_system.START),
            ):
                with self.assertRaises(ActivityError):
                    self.carry(asked)
                self.assertEqual(self.ran(), [])
                self.assertEqual(self.steps(asked.id), there)

    def test_what_a_file_holds_is_taken_as_its_type_says(self) -> None:
        text = """vm list --query "[?name=='a b'].id"\n -o json\n"""
        words = ["vm", "list", "--query", "[?name=='a b'].id", "-o", "json"]
        for file, args in (("words", words), ("one", [text.strip()])):
            system = mock.Mock(file=file)
            asked = carry._asked(Request("r", "ask", (), "x", text), system)
            self.assertEqual(asked, {"args": args, "file": None})
        # A folder of Azure DevOps, out of quotes and in both kinds.
        text = r"""--path \Team\Night "\Team A" '\Team B\'
            "a \"b\" c" 'it'\''s' {\"a\":1} """
        wanted = [
            "--path",
            r"\Team\Night",
            r"\Team A",
            "\\Team B\\",
            'a "b" c',
            "it's",
            '{"a":1}',
        ]
        of = mock.Mock(file="words")
        asked = carry._asked(Request("r", "ask", (), "x", text), of)
        self.assertEqual(asked["args"], wanted)
        kept = carry._asked(Request("r", "ask", (), "x", text), mock.Mock(file="text"))
        self.assertEqual(kept, {"args": [], "file": text})
        odd = Request("r", "ask", (), "x", 'vm list "')
        with self.assertRaises(carry.RefusedError):
            carry._asked(odd, mock.Mock(file="words"))


class TheWholeCommand(Machine):
    def setUp(self) -> None:
        super().setUp()
        self.connect()

    def ask(self, does: str, *more: str, **settings: object) -> tuple[int, str, str]:
        return self.cela("ask", "web-check", f"{does}.example.com", *more, **settings)

    def nothing_is_left(self) -> None:
        """Checks that no folder stays, once whoever comes after has looked."""
        # Windows keeps the folder for as long as a process ends in it.
        ends = time.monotonic() + 5
        while self.left() and time.monotonic() < ends:
            time.sleep(0.05)
            self.assertEqual(settle(self.here), [])
        self.assertEqual(self.left(), [])

    def test_it_prints_the_answer_and_leaves_nothing_behind(self) -> None:
        status, out, errors = self.ask("host")
        self.assertEqual((status, errors), (0, ""))
        self.assertEqual(out, "outcome: done\nhost answered\n")
        self.assertEqual(self.steps(), ["received", "started", "ended"])
        self.assertEqual(self.left(), [])

    def test_several_at_once_each_have_their_answer_and_one_ending(self) -> None:
        names = [f"h{number}" for number in range(12)]
        with ThreadPoolExecutor(len(names)) as pool:
            slow = pool.submit(self.ask, "slow")
            done = list(pool.map(self.ask, names))
            self.assertEqual(slow.result()[0], 0)
        self.assertEqual({x[0] for x in done}, {0})
        self.assertEqual([x[1].split()[2] for x in done], names)
        by_id: dict[str, list[str]] = {}
        for line in self.lines():
            by_id.setdefault(line["id"], []).append(line["step"])
        self.assertEqual(len(by_id), len(names) + 1)
        self.assertEqual(
            {tuple(steps) for steps in by_id.values()},
            {("received", "started", "ended")},
        )

    def test_one_that_takes_too_long_ends_in_time_and_says_what_to_do(self) -> None:
        for does in ("starts-another", "stops-by-itself"):
            began = time.monotonic()
            status, out, _ = self.ask(does, "--seconds", "3")
            with self.subTest(does):
                self.assertLess(time.monotonic() - began, 10)
                self.assertEqual(status, 1)
                self.assertIn("--seconds 60", out)
        other = int((self.here.root / "other").read_text(encoding="utf-8"))
        self.assertTrue(is_gone(other))
        with self.all_are_old():
            self.nothing_is_left()

    def test_cut_at_any_step_it_leaves_no_process_and_one_ending(self) -> None:
        for after, does, ending in (
            ("received", "host", "interrupted"),
            ("started", "host", "interrupted"),
            ("the task", "starts-another", "interrupted"),
            ("the answer's file", "host", "done"),
            ("ended", "host", None),
        ):
            with self.subTest(after):
                (self.here.root / "ran").unlink(missing_ok=True)
                self.assertNotEqual(self.ask(does, die_after=after)[0], 0)
                if after == "the task":
                    other = int((self.here.root / "other").read_text(encoding="utf-8"))
                    self.assertTrue(is_gone(other))
                for ran in self.ran():
                    self.assertTrue(is_gone(int(ran.split()[1])))
                [left] = self.left()
                self.assertEqual(alive(self.here), set())
                # Under a minute old, it is taken for one that is being made.
                self.assertEqual(settle(self.here), [])
                with self.all_are_old():
                    said = settle(self.here)
                    self.assertEqual(settle(self.here), [])
                    self.nothing_is_left()
                self.assertEqual(len(said), 0 if ending is None else 1)
                self.assertEqual(self.left(), [])
                endings = [x for x in self.lines(left) if x["step"] == "ended"]
                self.assertEqual(
                    [x["outcome"] for x in endings], [ending] if ending else ["done"]
                )

    def test_a_change_that_was_cut_may_have_been_applied(self) -> None:
        number = new_id(now())
        activity = Activity(self.here)
        activity.write("received", number, connection="web-check", request={})
        activity.write("started", number, connection="web-check", verdict=["insert"])
        (self.here.running / number).mkdir(parents=True)
        with self.all_are_old():
            [said] = settle(self.here)
        self.assertIn("may have been applied", str(said))

    def test_one_alive_is_left_alone(self) -> None:
        process = self.start("ask", "web-check", "slow.example.com")
        while not alive(self.here):
            time.sleep(0.02)
        with self.all_are_old():
            self.assertEqual(settle(self.here), [])
        self.assertEqual(self.ended(process)[0], 0)
        self.assertEqual(self.steps(), ["received", "started", "ended"])

    def test_with_nobody_to_read_it_there_is_one_ending_and_no_traceback(self) -> None:
        process = self.start("ask", "web-check", "slow.example.com")
        process.stdin.close()
        process.stdout.close()
        with process.stderr:
            errors = process.stderr.read()
        self.assertEqual((process.wait(30), errors), (1, b""))
        self.assertEqual(self.steps(), ["received", "started", "ended"])

    def test_the_file_comes_by_the_standard_input_too(self) -> None:
        text = "SELECT 'été €' AS [%PATH%]\r\n -- \"x\" & y"
        given = b"\xef\xbb\xbf" + text.encode()
        self.cela("ask", "web-check", "--file", "-", given=given)
        self.assertEqual(self.lines()[0]["request"]["file"], text)

    def test_an_input_that_nobody_closes_is_not_waited_for(self) -> None:
        for given in (b"", b"example.com"):
            process = self.start("ask", "web-check", "--file", "-", input_seconds=1)
            process.stdin.write(given)
            process.stdin.flush()
            with self.subTest(given), process.stdout, process.stderr:
                self.assertEqual(process.wait(20), 1)
                said = process.stderr.read()
                self.assertIn(b"the standard input did not end in 1 seconds", said)
            process.stdin.close()
        self.assertEqual(self.steps(), [])

    def test_what_is_kept_is_what_was_given(self) -> None:
        _, out, _ = self.ask("host")
        [path] = self.here.answers.glob("*/*.json")
        kept = json.loads(path.read_bytes())
        self.assertEqual(out, f"outcome: {kept['outcome']}\n{kept['text']}\n")
        self.assertEqual(answer_file(self.here, kept["id"]), path)


if __name__ == "__main__":
    unittest.main()
