"""The activity as the page shows it: its states, its filters and a request in full."""

import json
import os
import sys
import tempfile
import time
import unittest
import unittest.mock
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from base import request
from base.activity import PAGE, Activity, answer_file
from base.folders import Folders
from base.history import move_what_is_old
from base.page.monitor import _MAX_SHOWN, MAX_ROWS, Monitor, MonitorError
from base.request import Answer

TYPES = {"web-check": "host"}


class Watching(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folders = Folders(Path(tmp.name) / "cela")
        self.monitor = Monitor(self.folders)
        self.in_hand: set[str | None] = set()

    def write(
        self,
        *args: str,
        outcome: str | None = "done",
        why: str | None = None,
        verdict: object = "read",
        text: str | None = None,
        ago: timedelta = timedelta(),
        **more: Any,
    ) -> str:
        """Writes a request down as the command does, and returns its id."""
        asked = datetime.now(UTC) - ago
        number, file = request.new_id(asked), more.pop("file", None)
        made = request.Request(number, "ask", args, "web-check", file)
        activity, said = Activity(self.folders), {"connection": "web-check"}
        activity.write("received", made.id, request=made.written(), **said)
        if outcome != "refused":
            activity.write("started", made.id, verdict=verdict, **said)
        if outcome:
            data = request.answer_bytes(Answer(made.id, outcome, why, text))
            path = answer_file(self.folders, made.id)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            activity.write(
                "ended", made.id, outcome=outcome, why=why, seconds=1.5, **said, **more
            )
        if ago:
            self._date_back(made.id, asked)
        return made.id

    def _date_back(self, number: str, at: datetime) -> None:
        """Gives the lines of a request the time it would have had."""
        path = self.folders.activity / f"{at:%Y-%m-%d}.jsonl"
        lines = [json.loads(line) for line in path.read_text().splitlines()]
        for line in lines:
            if line["id"] == number:
                line["at"] = at.isoformat()
        path.write_text("".join(json.dumps(line) + "\n" for line in lines))

    def ask(self, **given: str) -> dict[str, Any]:
        """Returns a view as the browser gets it."""
        found = self.monitor.activity({"days": "7", **given}, TYPES, self.in_hand)
        return json.loads(json.dumps(found))

    def ids(self, **given: str) -> list[str]:
        return [row["id"] for row in self.ask(**given)["rows"]]

    def state(self, number: str) -> str:
        row = next(row for row in self.ask()["rows"] if row["id"] == number)
        return f"{row['state']} {row['colour']}"

    def full(self, number: str) -> dict[str, Any]:
        found = self.monitor.request({"id": number}, TYPES, self.in_hand)
        return json.loads(json.dumps(found))


class HowItEnded(Watching):
    def test_each_ending_has_its_state(self) -> None:
        for given, state in (
            ({}, "done OK"),
            ({"outcome": "refused", "why": "no"}, "refused bad"),
            ({"outcome": "failed", "why": "no"}, "failed bad"),
            ({"outcome": "may have been applied"}, "may have been applied bad"),
        ):
            with self.subTest(**given):
                self.assertEqual(self.state(self.write("a", **given)), state)

    def test_one_with_no_ending_runs_only_while_somebody_has_it(self) -> None:
        number = self.write("a", outcome=None)
        self.assertEqual(self.state(number), "unfinished bad")
        self.in_hand = {number}
        self.assertEqual(self.state(number), "running warn")

    def test_what_a_version_of_before_wrote_still_shows(self) -> None:
        number, copy = (request.new_id(datetime.now(UTC)) for _ in range(2))
        path = self.folders.activity / f"{datetime.now(UTC):%Y-%m-%d}.jsonl"
        path.parent.mkdir(parents=True)
        at = datetime.now(UTC).isoformat()
        for line in (
            {"id": number, "step": "unreadable", "why": "another key"},
            {"id": copy, "step": "repeated"},
        ):
            with path.open("a", encoding="utf-8") as file:
                file.write(json.dumps({"at": at, **line}) + "\n")
        self.assertEqual(self.state(number), "unreadable bad")
        self.assertEqual(self.ids(refused="1"), [number])
        self.assertEqual(self.full(number)["why"], "another key")
        self.assertEqual(self.state(copy), "repeated off")

    def test_a_test_of_the_pages_says_who_asked(self) -> None:
        number = request.new_id(datetime.now(UTC))
        page = Activity(self.folders, PAGE)
        page.write("started", number, connection="web-check", verdict="read")
        self.assertEqual(self.state(number), "unfinished bad")
        page.write("ended", number, connection="web-check", outcome="done", seconds=1)
        self.assertEqual(self.state(number), "done OK")
        full = self.full(number)
        self.assertEqual((full["by"], full["asked"]), ("page", "Test"))
        self.assertIsNone(full["answer"])
        self.assertIsNone(self.monitor.last_problem(TYPES, set()))

    def test_the_last_problem_is_the_agents_newest_one(self) -> None:
        self.assertIsNone(self.monitor.last_problem(TYPES, set()))
        self.write("a", outcome="refused", why="the first")
        number = self.write("b", outcome="failed", why="the last")
        self.write("c")
        last = self.monitor.last_problem(TYPES, set())
        self.assertEqual((last["id"], last["why"]), (number, "the last"))


class Filtering(Watching):
    def test_the_days_are_those_of_this_machine_and_the_rest_is_still_there(
        self,
    ) -> None:
        numbers = [
            self.write("a", ago=timedelta(days=days)) for days in (0, 3, 20, 200)
        ]
        self.assertEqual(self.ids(days="1"), numbers[:1])
        self.assertEqual(self.ids(days="7"), numbers[:2])
        self.assertEqual(self.ids(days="30"), numbers[:3])
        self.assertEqual(self.ids(days="0"), numbers)
        self.assertEqual(self.ids(days="0", oldest="1"), numbers[::-1])

    def test_what_went_to_the_history_is_found_the_same(self) -> None:
        number = self.write("a", ago=timedelta(days=200), text="an old answer")
        before = self.ask(days="0"), self.full(number)
        move_what_is_old(self.folders)
        self.assertEqual(list(self.folders.activity.iterdir()), [])
        self.assertEqual(self.ask(days="0"), before[0])
        full = self.full(number)
        self.assertEqual(full["answer"]["text"], "an old answer")
        self.assertTrue(full["answer"]["file"].startswith("history/"))
        self.assertTrue(full["lines"][0]["file"].startswith("history/"))
        self.assertEqual(
            [line["text"] for line in full["lines"]],
            [line["text"] for line in before[1]["lines"]],
        )

    def test_what_the_command_carries_is_not_for_reading(self) -> None:
        carried = "\n\x00files\x00" + "eNo9zTkO"
        number = self.write("--copy", file=carried, text="main" + carried)
        full = self.full(number)
        self.assertEqual((full["asked"], full["answer"]["text"]), ("--copy", "main"))
        self.assertNotIn("eNo9zTkO", full["answer"]["raw"])
        # The line of the activity has it whole, as it has everything.
        self.assertIn("eNo9zTkO", full["lines"][0]["text"])

    def test_each_filter_keeps_its_own_and_the_counts_are_of_all(self) -> None:
        done = self.write("a")
        refused = self.write("b", outcome="refused", why="no")
        failed = self.write("c", outcome="failed", why="no")
        changed = self.write("d", verdict=["UPDATE"])
        self.assertEqual(set(self.ids(problems="1")), {refused, failed})
        self.assertEqual(self.ids(refused="1"), [refused])
        self.assertEqual(self.ids(changes="1"), [changed])
        self.assertEqual(len(self.ids(type="host", connection="web-check")), 4)
        self.assertEqual(self.ids(connection="another"), [])
        self.assertEqual(self.ids(environment="prod"), [])
        self.assertEqual(
            self.ask(refused="1")["counts"],
            {"all": 4, "problems": 2, "refused": 1, "changes": 1},
        )
        self.assertIn(done, self.ids())

    def test_the_search_looks_in_everything_it_says(self) -> None:
        number = self.write(
            "SELECT 1", file="FROM a.Table", outcome="failed", why="Off"
        )
        self.write("another")
        for words in (number[-8:], "from A.TABLE", "off", "failed", "select 1"):
            with self.subTest(words):
                self.assertEqual(self.ids(text=words), [number])
        self.assertEqual(len(self.ids(text="host check")), 2)
        self.assertEqual(self.ids(text="nothing like it"), [])

    def test_the_other_two_views(self) -> None:
        ran = [{"command": "az x list", "exit": 0, "seconds": 2}]
        ran.append({"command": "az y list", "exit": 1, "seconds": 3})
        number = self.write("a", ran=ran)
        refused = self.write("b", outcome="refused", why="no")
        alone = self.write("c")
        rows = self.ask(view="ran")["rows"]
        self.assertEqual({x["id"] for x in rows}, {number})
        self.assertEqual(len(rows), 2)
        self.assertEqual(self.ids(view="ran", text="az y"), [number])
        # In full it says the same.
        self.assertEqual(self.full(number)["ran"], ran)
        # What the agent asked for is never given as what ran.
        self.assertEqual(self.full(alone)["ran"], [])
        self.assertEqual(self.full(refused)["ran"], [])
        steps = self.ask(view="steps", oldest="1")["rows"]
        self.assertEqual(
            [row["step"] for row in steps if row["id"] == refused],
            ["received", "ended"],
        )
        self.assertEqual(len({row["key"] for row in steps}), len(steps))

    def test_only_the_first_are_drawn_and_all_are_counted(self) -> None:
        activity, now = Activity(self.folders), datetime.now(UTC)
        with unittest.mock.patch("base.activity.os.fsync"):
            for _ in range(MAX_ROWS + 5):
                activity.write("received", request.new_id(now), request={})
        shown = self.ask()
        self.assertEqual((len(shown["rows"]), shown["total"]), (MAX_ROWS, MAX_ROWS + 5))
        self.assertEqual(
            sum(sum(day.values()) for day in shown["days"].values()), MAX_ROWS + 5
        )


class Charting(Watching):
    def charts(self, **given: str) -> dict[str, Any]:
        """Returns what the charts are drawn from, as the browser gets it."""
        found = self.monitor.charts({"days": "7", **given}, TYPES, self.in_hand)
        return json.loads(json.dumps(found))

    def end_badly(self, why: str, times: int = 1, outcome: str = "failed") -> None:
        for _ in range(times):
            self.write("a", outcome=outcome, why=why)

    def test_each_request_of_the_agents_that_is_over_is_counted_once(self) -> None:
        self.write("a", rows=1)
        self.write("b", outcome="refused", why="no")
        self.write("c", outcome="may have been applied")
        self.write("d", outcome=None)
        self.in_hand = {self.write("e", outcome=None)}
        now = datetime.now(UTC)
        page, cela = Activity(self.folders, PAGE), Activity(self.folders)
        page.write("started", request.new_id(now), connection="web-check")
        listed = request.new_id(now)
        cela.write("received", listed, request={"kind": "list", "args": []})
        cela.write("ended", listed, outcome="done", seconds=1)
        found = self.charts()
        self.assertEqual(found["total"], 4)
        self.assertEqual(
            found["now"],
            {
                **{"all": 4, "done": 1, "refused": 1, "failed": 2},
                **{"typical": 1.5, "slowest": 1.5},
            },
        )
        self.assertEqual(len(self.ids(agent="1")), 4)
        # Nothing keeps a connection from being called as what answers a list.
        cela.write("ended", request.new_id(now), connection="Cela", outcome="done")
        self.assertEqual(self.charts()["total"], 5)

    def test_the_time_of_what_was_refused_does_not_count(self) -> None:
        activity, now = Activity(self.folders), datetime.now(UTC)
        for seconds, outcome in (
            (1, "done"),
            (2, "failed"),
            (9, "done"),
            (0, "refused"),
        ):
            more = {"connection": "web-check", "outcome": outcome, "seconds": seconds}
            activity.write("ended", request.new_id(now), **more)
        [bar] = self.charts()["by_connection"]
        self.assertEqual((bar["typical"], bar["slowest"]), (2, 9))

    def test_the_list_of_what_a_bar_counts_has_as_many(self) -> None:
        other = request.new_id(datetime.now(UTC))
        cela = Activity(self.folders)
        for step in ("received", "ended"):
            more = {"outcome": "refused", "why": "no"} if step == "ended" else {}
            cela.write(step, other, connection="gone", **more)
        self.write("a")
        self.end_badly("no", 2)
        self.end_badly("no", 1, "refused")
        self.end_badly("Off; look at 'x'", 3)
        found = self.charts()
        for bar in found["by_type"]:
            with self.subTest(bar["name"]):
                listed = self.ids(agent="1", type=bar["name"])
                self.assertEqual(len(listed), bar["all"])
        self.assertEqual(
            [(bar["name"], bar["type"], bar["all"]) for bar in found["by_connection"]],
            [("web-check", "host", 7), (None, None, 1)],
        )
        for ending, count in (("refused", 2), ("failed", 5)):
            reasons = found["reasons"][ending]["top"]
            self.assertEqual(sum(each["all"] for each in reasons), count)
            for each in reasons:
                with self.subTest(each["name"]):
                    listed = self.ids(agent="1", reason=each["name"])
                    self.assertEqual(len(listed), each["all"])

    def test_the_same_reason_is_one_whatever_is_of_each_request(self) -> None:
        for why in (
            "Invalid object name 'dbo.one'. Line 1",
            'Invalid object name "dbo.two"',
            "Invalid object name 'three'; look at it",
        ):
            self.end_badly(why)
        self.end_badly("request 1f3c22ab-0000 of 1234567 stopped")
        self.end_badly("request 9d3c22ab-1111 of 7654321 stopped")
        self.end_badly("this connection's own and the owner's: HTTP 404")
        self.assertEqual(
            {x["name"]: x["all"] for x in self.charts()["reasons"]["failed"]["top"]},
            {
                "failed: Invalid object name '…'": 3,
                "failed: request … of … stopped": 2,
                "failed: this connection's own and the owner's: HTTP 404": 1,
            },
        )

    def test_nor_does_it_matter_how_long_what_is_in_quotes_is(self) -> None:
        for name in ("a", "b" * 40, "c" * 700):
            self.end_badly(f"{'so ' * 90}'{name}' of '{name}'")
        self.assertEqual(len(self.charts()["reasons"]["failed"]["top"]), 1)

    def test_a_connection_called_none_is_not_what_has_no_connection(self) -> None:
        now = datetime.now(UTC)
        Activity(self.folders).write("ended", request.new_id(now), outcome="done")
        with unittest.mock.patch.dict(TYPES, {"None": "host"}):
            [bar] = self.charts()["by_type"]
            self.assertEqual((bar["name"], len(self.ids(type="none"))), ("none", 1))

    @unittest.skipIf(sys.platform == "win32", "Windows takes no time zone from TZ")
    def test_the_days_before_go_by_the_clock_though_its_hour_changed(self) -> None:
        self.addCleanup(time.tzset)
        self.enterContext(unittest.mock.patch.dict(os.environ, TZ="Europe/Madrid"))
        time.tzset()
        # Its hour changed on the 29th of March and on the 25th of October.
        for day in ((2026, 3, 29), (2026, 4, 2), (2026, 10, 25), (2026, 10, 28)):
            today = datetime(*day, 10)
            days = 1 if day[2] in (29, 25) else 7
            folders = Folders(self.folders.root / f"{today:%m-%d}")
            for clock in (timedelta(minutes=-30), timedelta(minutes=30)):
                at = (today - timedelta(days=days) + clock).astimezone(UTC)
                with unittest.mock.patch("base.activity.datetime") as clocks:
                    clocks.now.return_value = at
                    Activity(folders).write("ended", request.new_id(at), outcome="done")
            with (
                self.subTest(day),
                unittest.mock.patch("base.page.monitor.datetime", wraps=datetime) as of,
                unittest.mock.patch("base.page.monitor.date", wraps=date) as today_is,
            ):
                of.now.return_value = today
                today_is.today.return_value = today.date()
                found = Monitor(folders).charts({"days": str(days)}, TYPES, set())
                self.assertEqual(found["before"]["all"], 1)

    def test_the_reasons_that_are_not_shown_are_counted(self) -> None:
        for name in "hgfedcba":
            self.end_badly(f"no {name}")
        found = self.charts()["reasons"]["failed"]
        self.assertEqual(found["top"][0]["name"], "failed: no a")
        self.assertEqual((len(found["top"]), found["others"]), (6, 2))

    def test_the_filters_hold_and_those_of_an_ending_do_not(self) -> None:
        self.write("a")
        self.end_badly("no")
        self.assertEqual(self.charts(refused="1", problems="1", text="x")["total"], 2)
        self.assertEqual(self.charts(type="host", connection="web-check")["total"], 2)
        empty = self.charts(connection="another")
        self.assertEqual((empty["total"], empty["by_type"]), (0, []))
        self.assertEqual(empty["connections"], ["web-check"])

    def test_the_days_before_are_as_many_and_as_far_into_the_last(self) -> None:
        for days in (0, 1, 8, 9):
            self.write("a", ago=timedelta(days=days))
        # Later than now on the last of the days before, if there is a later that day.
        later = datetime.now().astimezone() + timedelta(minutes=1)
        if later.date() == datetime.now().date():
            self.write("a", ago=timedelta(days=7) - timedelta(minutes=1))
        found = self.charts()
        self.assertEqual((found["total"], found["before"]["all"]), (2, 2))
        self.assertIsNone(self.charts(days="0")["before"])

    def test_every_day_has_its_column_though_nothing_was_asked(self) -> None:
        self.write("a")
        self.write("b", ago=timedelta(days=3), outcome="refused", why="no")
        found = self.charts()
        self.assertEqual((found["each"], len(found["columns"])), ("day", 7))
        self.assertEqual(found["columns"][-1]["done"], 1)
        self.assertEqual(found["columns"][-4]["refused"], 1)
        self.assertEqual(len(found["columns"][-2]), 1)
        self.assertEqual(self.charts(days="1")["each"], "hour")

    def test_a_long_time_goes_by_weeks_and_a_longer_one_by_months(self) -> None:
        self.write("a")
        for ago, each in ((40, "day"), (200, "week"), (900, "month")):
            self.write("b", ago=timedelta(days=ago))
            move_what_is_old(self.folders)
            found = self.charts(days="0")
            with self.subTest(each):
                self.assertEqual(found["each"], each)
                counted = sum(x.get("done", 0) for x in found["columns"])
                self.assertEqual(counted, found["total"])
                starts = [x["at"] for x in found["columns"]]
                self.assertEqual(starts, sorted(set(starts)))


class InFull(Watching):
    def test_its_lines_and_its_answer_are_those_of_the_disk(self) -> None:
        self.write("before")
        number = self.write("pypi.org", "/x", text="200 OK\nand more")
        full = self.full(number)
        [file] = self.folders.activity.iterdir()
        disk = file.read_text(encoding="utf-8").splitlines()
        for line in full["lines"]:
            self.assertEqual(line["file"], f"activity/{file.name}")
            self.assertEqual(line["text"], disk[line["line"] - 1])
        self.assertEqual([line["line"] for line in full["lines"]], [4, 5, 6])
        kept = answer_file(self.folders, number).read_text(encoding="utf-8")
        self.assertEqual(full["answer"]["raw"], kept)
        self.assertEqual(full["answer"]["text"], "200 OK\nand more")
        self.assertEqual(full["asked"], "pypi.org /x")
        self.assertFalse(full["answer"]["cut"])

    def test_of_a_long_answer_its_beginning_is_shown_and_it_says_so(self) -> None:
        number = self.write("a", text="x" * (_MAX_SHOWN + 1))
        answer = self.full(number)["answer"]
        self.assertTrue(answer["cut"] and answer["text_cut"])
        self.assertEqual(len(answer["text"]), _MAX_SHOWN)
        self.assertEqual(len(answer["raw"]), _MAX_SHOWN)
        self.assertGreater(answer["bytes"], _MAX_SHOWN)
        # On the disk a letter with an accent takes six, and here one.
        number = self.write("a", text="é" * (_MAX_SHOWN // 2))
        answer = self.full(number)["answer"]
        self.assertTrue(answer["cut"] and not answer["text_cut"])

    def test_what_cannot_be_seen_is_written_as_its_code(self) -> None:
        hidden = "a\u202eb\u200bc\x1b[31m"
        number = self.write(hidden, outcome="failed", why=hidden, text=hidden)
        full, row = self.full(number), self.ask()["rows"][0]
        for text in (full["asked"], full["why"], full["answer"]["text"], row["asked"]):
            self.assertEqual(text, "a\\u202eb\\u200bc\\u001b[31m")

    def test_nor_in_the_name_of_a_connection_there_is_not(self) -> None:
        number = request.new_id(datetime.now(UTC))
        name = "web-check\u202e" + "x" * 5000
        Activity(self.folders).write("received", number, connection=name, request={})
        shown = self.ask()
        for text in (shown["rows"][0]["connection"], *shown["connections"]):
            self.assertTrue(text.startswith("web-check\\u202ex"))
            self.assertLess(len(text), 400)
        self.assertEqual(self.ids(connection=shown["connections"][0]), [number])
        self.assertEqual(self.full(number)["connection"], shown["connections"][0])

    def test_an_answer_that_is_not_there_or_is_not_one_is_not_made_up(self) -> None:
        number = self.write("a", text="x")
        path = answer_file(self.folders, number)
        for data in (b"[1]", b"{", b'{"text": 5}'):
            path.write_bytes(data)
            with self.subTest(data):
                answer = self.full(number)["answer"]
                self.assertEqual((answer["text"], answer["raw"]), (None, data.decode()))
        path.unlink()
        self.assertIsNone(self.full(number)["answer"])

    def test_what_is_not_an_id_reaches_no_file(self) -> None:
        for number in ("", "x", "../../config/app", "r-20261216T101010-0000000g"):
            with self.subTest(number), self.assertRaises(MonitorError):
                self.monitor.request({"id": number}, TYPES, set())
        with self.assertRaisesRegex(MonitorError, "has nothing of"):
            self.full(request.new_id(datetime.now(UTC)))


class WhatCannotBeRead(Watching):
    def test_a_line_that_was_cut_is_said_and_the_rest_shows(self) -> None:
        first = self.write("a")
        [file] = self.folders.activity.iterdir()
        with file.open("a", encoding="utf-8") as handle:
            handle.write('{"at": "2026-1\n[1]\n')
        last = self.write("b")
        shown = self.ask()
        self.assertEqual({row["id"] for row in shown["rows"]}, {first, last})
        self.assertEqual(
            shown["broken"], {f"activity/{file.name}": "2 of its lines are cut"}
        )

    def test_one_cut_at_the_end_is_said_though_nothing_follows_it(self) -> None:
        self.write("a")
        [file] = self.folders.activity.iterdir()
        with file.open("a", encoding="utf-8") as handle:
            handle.write('{"at": "2026-1')
        [said] = self.ask()["broken"].values()
        self.assertEqual(said, "1 of its lines are cut")

    def test_an_answer_that_is_there_and_cannot_be_read_is_said(self) -> None:
        number = self.write("a", text="x")
        self.assertIsNone(self.full(number)["answer"]["broken"])
        path = answer_file(self.folders, number)
        path.write_bytes(b'{"text": "x')
        self.assertIn("it is not one", self.full(number)["answer"]["broken"])
        path.unlink()
        path.mkdir()
        self.assertIn("it cannot be read", self.full(number)["answer"]["broken"])

    def test_a_file_that_cannot_be_read_is_said(self) -> None:
        self.write("a")
        (self.folders.activity / f"{datetime.now(UTC):%Y-%m-%d}.page.jsonl").mkdir()
        shown = self.ask()
        self.assertEqual(len(shown["rows"]), 1)
        self.assertEqual(len(shown["broken"]), 1)

    def test_lines_with_odd_values_do_not_break_it(self) -> None:
        activity, number = Activity(self.folders), request.new_id(datetime.now(UTC))
        activity.write("received", number, connection=5, request=[1], asked_at=7)
        activity.write("started", number, verdict={"a": 1})
        activity.write("ended", number, outcome=3, why=[1], seconds="x", ran=[1, {}])
        with (
            self.folders.activity / f"{number[2:6]}-{number[6:8]}-{number[8:10]}.jsonl"
        ).open("a") as file:
            file.write(
                json.dumps(
                    {
                        "at": "x",
                        "id": request.new_id(datetime.now(UTC)),
                        "step": "received",
                    }
                )
                + "\n"
            )
        for view in ("requests", "ran", "steps"):
            with self.subTest(view):
                self.assertTrue(self.ask(view=view)["rows"])
        self.assertEqual(self.full(number)["took"], None)

    def test_with_no_activity_there_is_nothing(self) -> None:
        self.assertEqual(self.ask()["rows"], [])


if __name__ == "__main__":
    unittest.main()
