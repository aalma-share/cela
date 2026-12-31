"""What the page shows and changes: the connections, their tests and their files."""

import json
import sys
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from unittest import mock

from base import apart, ran, update
from base.activity import PAGE, Activity, ActivityError
from base.config import ConfigError, read_connections
from base.errors import CelaError
from base.files import ChangedError
from base.lock import HeldError
from base.page import page
from base.page.page import Page, PageError
from base.request import new_id
from base.running import running, settle
from base.systems import Outcome, systems
from tests import stand_in_system
from tests.machine import CLOUD, WEB_CHECK, Machine, is_gone, now

NEW = {
    "type": "host",
    "was": None,
    "name": "new-check",
    "about": "",
    "hosts": "a.example.com,  *.example.net ,",
}


SQL = """[[connection]]
name = "dw-dev"
environment = "dev"
server = "sql.example.com"
database = "dw"
user = "reader"
"""


class ThePage(Machine):
    def setUp(self) -> None:
        super().setUp()
        self.enterContext(mock.patch.object(apart, "_START", stand_in_system.START))
        self.page = self.open()

    def open(self) -> Page:
        page = Page(self.here)
        self.addCleanup(page.lock.close)
        return page

    def state(self) -> dict[str, Any]:
        """Returns the state as the browser gets it."""
        return json.loads(json.dumps(self.page.state({})))

    def shown(self, name: str = "web-check") -> dict[str, Any]:
        return next(x for x in self.state()["connections"] if x["name"] == name)

    def save(self, **given: Any) -> dict[str, Any]:
        mark = self.state()["marks"]["host"]
        return self.page.save({"mark": mark, **NEW, **given})

    def file(self) -> str:
        return (self.here.connections / "host.toml").read_text(encoding="utf-8")


class WhatItShows(ThePage):
    def test_with_no_connection_it_shows_the_machine_and_the_types(self) -> None:
        state = self.state()
        self.assertEqual(state["connections"], [])
        self.assertEqual((state["client"], state["running"]), (None, 0))
        self.assertEqual(state["folder"], str(self.here.root))
        self.assertEqual([x["id"] for x in state["types"]], list(systems()))

    def test_a_type_reached_by_commands_shows_every_one(self) -> None:
        for kind in self.state()["types"]:
            with self.subTest(kind["id"]):
                there = self.page.commands({"type": kind["id"]})
                self.assertEqual(kind["commands"], sum(map(len, there.values())))
                self.assertEqual(there, systems()[kind["id"]].commands)
        azure = self.page.commands({"type": "azure"})
        self.assertIn("group list", azure["Resources, groups and deployments"])
        with self.assertRaisesRegex(PageError, "no type"):
            self.page.commands({"type": "other"})

    def test_a_connection_shows_what_its_file_says(self) -> None:
        self.connect(WEB_CHECK)
        shown = self.shown()
        self.assertEqual(shown["settings"]["hosts"], ["pypi.org", "*.example.com"])
        self.assertEqual(shown["file"] + "\n", WEB_CHECK)
        self.assertIn("where the drivers come from", shown["searched"])
        self.assertEqual((shown["tested"], shown["worked"]), (None, None))

    def test_a_file_with_a_mistake_is_named_and_the_rest_shows(self) -> None:
        self.connect("[[connection]\n")
        state = self.state()
        self.assertEqual(list(state["mistakes"]), ["host.toml"])
        self.assertEqual(state["connections"], [])

    def test_its_mark_changes_with_the_files_and_the_activity(self) -> None:
        marks = [self.page.mark()]
        self.connect(WEB_CHECK)
        marks.append(self.page.mark())
        self.page.test({"was": "web-check"})
        marks.append(self.page.mark())
        self.assertEqual(len(set(marks)), 3)
        self.assertEqual(self.page.mark(), marks[-1])

    def test_it_says_that_there_is_a_newer_version_and_how_it_is_not_known(
        self,
    ) -> None:
        found = {"version": "9.0.0", "changes": "- More"}
        for looks, why, shown in (
            ({"return_value": found}, None, found),
            ({"side_effect": update.UpdateError("no answer")}, "no answer", None),
        ):
            self.page.lock.close()
            with mock.patch.object(update, "newer", **looks):
                self.page = self.open()
                while not self.page.newer["looked"]:
                    time.sleep(0.01)
            wanted = {"looked": True, "why": why, "found": shown}
            self.assertEqual(self.state()["newer"], wanted)

    def test_a_changed_install_is_told_when_it_opens_and_nothing_runs(self) -> None:
        self.assertIsNone(self.state()["looked"])
        self.connect()
        own = self.install()
        self.assertIsNotNone(self.state()["looked"])
        (own / "README.md").write_text("edited")
        self.assertIsNotNone(self.state()["looked"])
        mark = self.page.mark()
        self.page.lock.close()
        self.page = self.open()
        self.assertNotEqual(self.page.mark()[:4], mark[:4])
        for does, given in (
            (self.page.state, {}),
            (self.page.test, {"was": "web-check"}),
            (self.page.install, {"driver": page._drivers()[0].id}),
        ):
            with self.assertRaisesRegex(CelaError, "not as they were published"):
                does(given)
        self.assertEqual(self.lines(), [])
        (own / "README.md").write_text("as published")
        self.assertEqual(self.page.test({"was": "web-check"})["outcome"], "done")

    def test_what_a_version_of_before_left_is_shown(self) -> None:
        self.assertEqual(self.state()["leftovers"], [])
        (self.here.root / "keys").mkdir()
        self.assertEqual(self.state()["leftovers"], [str(self.here.root / "keys")])

    def test_only_one_is_open_at_a_time(self) -> None:
        with self.assertRaisesRegex(HeldError, "open already"):
            Page(self.here)

    def test_what_runs_is_told_by_its_lock(self) -> None:
        number = new_id(now())
        Activity(self.here).write("received", number, request={})
        shown = {"days": "7"}
        marks = [self.page.mark()]
        self.assertEqual(self.page.activity(shown)["rows"][0]["state"], "unfinished")
        with running(self.here, number):
            marks.append(self.page.mark())
            self.assertEqual(self.state()["running"], 1)
            self.assertEqual(self.page.activity(shown)["rows"][0]["state"], "running")
            self.assertEqual(self.page.request({"id": number})["state"], "running")
        marks.append(self.page.mark())
        self.assertEqual(self.state()["running"], 0)
        self.assertNotEqual(marks[0], marks[1])
        self.assertEqual(marks[0], marks[2])

    def test_days_that_are_not_offered_are_refused(self) -> None:
        for given in ({}, {"days": "-1"}, {"days": "9" * 30}, {"days": "x"}):
            with self.subTest(given), self.assertRaises(PageError):
                self.page.activity(given)
            with self.subTest(given), self.assertRaises(PageError):
                self.page.charts(given)


class Closing(ThePage):
    def test_it_waits_for_an_installation_and_lets_another_one_open(self) -> None:
        running, let_go = threading.Event(), threading.Event()

        def install(*_: object) -> None:
            running.set()
            let_go.wait(10)

        with (
            mock.patch.object(page.drivers, "install", install),
            mock.patch.object(page, "_STOP_SECONDS", 0.1),
        ):
            asked = [{"driver": "sqlserver"}]
            first = threading.Thread(target=self.page.install, args=asked)
            said: list[str] = []
            closing = threading.Thread(target=self.page.close, args=[said.append])
            first.start()
            running.wait(10)
            closing.start()
            closing.join(0.3)
            self.assertTrue(closing.is_alive())
            let_go.set()
            closing.join(10)
            first.join(10)
        wanted = ["a driver is being installed: this ends when that does"]
        self.assertEqual(said, wanted)
        self.assertEqual(self.lines()[-1]["outcome"], "done")
        self.open()

    def test_a_test_whose_page_was_killed_is_ended_by_the_next_one(self) -> None:
        self.connect(WEB_CHECK)
        number = new_id(now())
        started = {"connection": "web-check", "verdict": "read", "settings": {}}
        started["settings"] = {"hosts": ["pypi.org", "*.example.com"]}
        Activity(self.here, PAGE).write("started", number, **started)
        (self.here.running / number).mkdir(parents=True)
        for _ in range(2):
            self.page.lock.close()
            with self.all_are_old():
                self.page = self.open()
        _, ended = self.lines(number)
        self.assertEqual(ended["outcome"], "interrupted")
        self.assertEqual(ended["connection"], "web-check")
        # It says nothing of the connection, so the test before it still counts.
        self.assertIsNone(self.shown()["tested"])

    def test_one_that_cannot_be_ended_does_not_keep_the_page_from_opening(self) -> None:
        self.connect(WEB_CHECK)
        number = new_id(now())
        damaged = {"at": now().isoformat(), "id": number[:-1] + "#", "step": "started"}
        for text in (json.dumps(damaged) + "\n", None):
            if text is None:
                Activity(self.here, PAGE).write("started", number, connection="x")
                (self.here.running / number).mkdir(parents=True)
            else:
                self.here.activity.mkdir(parents=True)
                path = self.here.activity / f"{now():%Y-%m-%d}.page.jsonl"
                path.write_text(text, encoding="utf-8")
            self.page.lock.close()
            failed = ActivityError("the disk is full")
            with (
                self.all_are_old(),
                mock.patch.object(Activity, "write", side_effect=failed),
            ):
                self.page = self.open()
            self.assertEqual(self.state()["mistakes"], {})


class SavesAtOnce(ThePage):
    def test_only_one_is_taken_and_the_others_are_told(self) -> None:
        for turn in range(10):
            given = {**NEW, "mark": self.state()["marks"]["host"]}
            together = threading.Barrier(4)

            def save(name: str) -> str | None:
                together.wait(10)  # noqa: B023
                try:
                    return self.page.save(given | {"name": name})["name"]  # noqa: B023
                except CelaError:
                    return None

            with ThreadPoolExecutor(4) as pool:
                names = list(pool.map(save, [f"n{turn}-{n}" for n in range(4)]))
            [taken] = [name for name in names if name]
            self.assertIn(taken, {x["name"] for x in self.state()["connections"]})


class SigningIn(ThePage):
    def setUp(self) -> None:
        super().setUp()
        self.connect(SQL, "sqlserver")

    @unittest.skipIf(sys.platform == "win32", "it would open a terminal")
    def test_only_windows_has_its_terminal_opened(self) -> None:
        with self.assertRaisesRegex(PageError, "run cela sign-in dw-dev in a term"):
            self.page.sign_in({"was": "dw-dev"})

    def test_the_terminal_stays_open(self) -> None:
        with (
            mock.patch.object(page.sys, "platform", "win32"),
            mock.patch.object(page.subprocess, "CREATE_NEW_CONSOLE", 16, create=True),
            mock.patch.object(page.subprocess, "Popen") as started,
        ):
            self.page.sign_in({"was": "dw-dev"})
        [command], more = started.call_args
        launcher = str(self.here.program / "cela.cmd")
        self.assertEqual(command[1:], ["/k", launcher, "sign-in", "dw-dev"])
        self.assertEqual(more, {"creationflags": 16})


class WhatItChanges(ThePage):
    def test_one_that_is_added_is_in_its_file_and_reads_only(self) -> None:
        self.assertEqual(self.save(), {"name": "new-check"})
        made = read_connections(self.here).found["new-check"]
        self.assertEqual(made.settings["hosts"], ["a.example.com", "*.example.net"])
        self.assertEqual((list(made.allow), made.paused), ([], False))

    def test_one_that_is_edited_keeps_its_pause_and_the_rest_of_the_file(self) -> None:
        self.connect("# mine\n" + WEB_CHECK + "paused = true\n")
        self.save(was="web-check", name="renamed", about="Other words")
        self.assertTrue(self.file().startswith("# mine\n"))
        made = read_connections(self.here).found["renamed"]
        self.assertEqual((made.about, made.paused), ("Other words", True))

    def test_a_pause_goes_to_the_file_and_back(self) -> None:
        self.connect(WEB_CHECK)
        for paused in (True, False):
            mark = self.state()["marks"]["host"]
            self.page.pause({"was": "web-check", "paused": paused, "mark": mark})
            self.assertEqual(self.shown()["paused"], paused)
        self.assertEqual(self.file(), WEB_CHECK)
        self.assertEqual(len(list(self.here.before.glob("*/*-host.toml"))), 2)

    def test_a_file_changed_meanwhile_is_left_as_it_is(self) -> None:
        self.connect(WEB_CHECK)
        mark = self.state()["marks"]["host"]
        self.connect(WEB_CHECK + "# by hand\n")
        with self.assertRaises(ChangedError):
            self.page.save({**NEW, "mark": mark})
        with self.assertRaises(ChangedError):
            self.page.pause({"was": "web-check", "paused": True, "mark": mark})
        self.assertEqual(self.file(), WEB_CHECK + "# by hand\n")

    def test_what_is_not_right_is_refused_and_nothing_written(self) -> None:
        self.connect(WEB_CHECK)
        for given, error in (
            ({"type": "another"}, PageError),
            ({"type": ["host"]}, PageError),
            ({"was": "nobody"}, PageError),
            ({"was": ["web-check"]}, PageError),
            ({"name": {"a": 1}}, PageError),
            ({"hosts": ["a.example.com"]}, PageError),
            ({"name": ""}, ConfigError),
            ({"name": "web-check"}, ConfigError),
            ({"name": 'a"\nallow = ["all"]'}, ConfigError),
            ({"hosts": ""}, ConfigError),
            ({"hosts": "not a host"}, ConfigError),
            ({"about": "two\nlines"}, ConfigError),
        ):
            with self.subTest(given), self.assertRaises(error):
                self.save(**given)
        self.assertEqual(self.file(), WEB_CHECK)

    def test_one_of_azure_is_saved_with_no_tenant_and_then_with_one(self) -> None:
        new = {"type": "azure", "was": None, "name": "cloud-dev", "environment": "dev"}
        new |= {"subscription": "11111111-1111-1111-1111-111111111111"}
        new |= {"signs_in_as": "reader@example.com", "tenant": ""}
        self.page.save({**new, "mark": self.state()["marks"]["azure"]})
        path = self.here.connections / "azure.toml"
        self.assertEqual(path.read_text(encoding="utf-8"), CLOUD)
        self.assertIsNone(self.shown("cloud-dev")["settings"]["tenant"])
        new |= {"was": "cloud-dev", "tenant": "33333333-3333-3333-3333-333333333333"}
        self.page.save({**new, "mark": self.state()["marks"]["azure"]})
        self.assertIn('tenant = "3333', path.read_text(encoding="utf-8"))

    def test_the_browser_cannot_give_an_exception_that_the_type_has_not(self) -> None:
        self.save(allow=["anything"], paused=True, environment="prod")
        made = read_connections(self.here).found["new-check"]
        self.assertEqual((list(made.allow), made.paused), ([], False))
        self.assertIsNone(made.environment)


class Testing(ThePage):
    def test_it_is_written_down_in_the_pages_own_file(self) -> None:
        self.connect(WEB_CHECK)
        ended = self.page.test({"was": "web-check"})
        self.assertEqual((ended["outcome"], ended["text"]), ("done", "pypi answered"))
        [file] = self.here.activity.iterdir()
        self.assertTrue(file.name.endswith(".page.jsonl"))
        started, over = self.lines()
        self.assertEqual((started["step"], started["verdict"]), ("started", "read"))
        self.assertEqual((over["step"], over["outcome"]), ("ended", "done"))
        self.assertEqual(started["connection"], "web-check")
        self.assertNotIn("ran", over)
        shown = self.shown()
        self.assertEqual((shown["tested"], shown["worked"]), ("done", over["at"]))

    def test_what_ran_is_written_down_too(self) -> None:
        self.connect(WEB_CHECK)
        ran = [{"command": "az group list", "exit": 0, "seconds": 1.5}]
        outcome = Outcome("done", text="x", ran=ran)
        with mock.patch.object(page.apart, "run", return_value=outcome):
            said = self.page.test({"was": "web-check"})
        self.assertEqual(self.lines()[-1]["ran"], ran)
        self.assertNotIn("ran", said)

    def test_what_there_is_to_add_is_looked_for_and_written_down(self) -> None:
        there = [{"label": "Sub data", "name": "sub-data", "settings": {"a": "b"}}]
        ran = [{"command": "az account list", "exit": 0, "seconds": 0.5}]
        outcome = Outcome("done", "two accounts", json.dumps(there), ran)
        with mock.patch.object(page.apart, "run", return_value=outcome) as runs:
            # The process apart is what says that it starts.
            runs.side_effect = lambda run, task, ends, started, python, stop: (
                started() or outcome
            )
            said = self.page.find({"type": "azure"})
        self.assertEqual(said, {"why": "two accounts", "found": there})
        task = runs.call_args.args[1]
        self.assertEqual(task, {"type": "azure", "do": "find", "with": []})
        started, ended = self.lines()
        self.assertEqual((started["finds"], started["verdict"]), ("azure", "read"))
        self.assertEqual((ended["outcome"], ended["ran"]), ("done", ran))
        given = {"days": "1", "view": "requests"}
        [row] = self.page.activity(given)["rows"]
        self.assertEqual((row["type"], row["connection"]), ("azure", None))
        self.assertEqual(row["asked"], "Look for what there is to add")
        self.assertEqual(self.page.request({"id": started["id"]})["by"], "page")

    def test_it_is_looked_for_only_where_the_owner_chose(self) -> None:
        outcome = Outcome("done", text="[]")
        with mock.patch.object(page.apart, "run", return_value=outcome) as runs:
            self.page.find({"type": "azuresql"})
            self.page.find({"type": "azuresql", "within": "one"})
        given = [call.args[1]["with"] for call in runs.call_args_list]
        self.assertEqual(given, [[], ["one"]])

    def test_a_look_that_is_stopped_ends_at_once_and_another_may_begin(self) -> None:
        with ThreadPoolExecutor() as pool:
            for ends in (lambda: self.page.stop({}), lambda: self.page.close(print)):
                (self.here.root / "ran").unlink(missing_ok=True)
                chosen = {"type": "azuresql", "within": "one"}
                look = pool.submit(self.page.find, chosen)
                while not self.ran():
                    time.sleep(0.01)
                began = time.monotonic()
                ends()
                self.assertLess(time.monotonic() - began, 10)
                said = {"why": "the owner stopped it", "found": []}
                self.assertEqual(look.result(1), said)
                self.assertTrue(is_gone(int(self.ran()[0].split()[1])))
        # Windows keeps a file of what was just stopped: who comes after deletes it.
        ends = time.monotonic() + 5
        while self.left() and time.monotonic() < ends:
            time.sleep(0.05)
            with self.all_are_old():
                self.assertEqual(settle(self.here), [])
        self.assertEqual(self.left(), [])
        *_, started, ended = self.lines()
        self.assertEqual(started["within"], "one")
        self.assertEqual(ended["outcome"], "interrupted")
        [row, _] = self.page.activity({"days": "1", "view": "requests"})["rows"]
        self.assertEqual(row["asked"], "Look for what there is to add in one")

    def test_it_is_looked_for_before_the_driver_is_installed(self) -> None:
        outcome = Outcome("failed", "nobody is signed in")
        with mock.patch.object(page.apart, "run", return_value=outcome) as runs:
            said = self.page.find({"type": "azuresql"})
        self.assertEqual(said, {"why": "nobody is signed in", "found": []})
        self.assertIsNone(runs.call_args.args[4])

    def test_a_driver_says_who_it_comes_from_before_it_is_installed(self) -> None:
        said = {x["id"]: x["from"] for x in self.state()["drivers"]}
        self.assertEqual(said["db2"], ["pypi.org"])
        self.assertEqual(said["ibmi"], ["pypi.org", "repo1.maven.org", "github.com"])

    def test_a_driver_is_installed_once_and_written_down(self) -> None:
        self.assertFalse(any(x["installed"] for x in self.state()["drivers"]))
        with mock.patch.object(page.drivers, "install") as install:
            install.side_effect = [CelaError("there is no network"), None]
            with ran.noted("python -m pip"):
                pass
            ended = self.page.install({"driver": "sqlserver"})
            self.assertEqual(ended["outcome"], "failed")
            self.assertEqual(self.lines()[-1]["ran"][0]["command"], "python -m pip")
            self.assertEqual(ended["why"], "there is no network")
            ended = self.page.install({"driver": "sqlserver"})
            self.assertEqual(ended, {"outcome": "done", "why": None})
        lines = [(x["step"], x.get("outcome")) for x in self.lines()]
        self.assertEqual(
            lines,
            [("started", None), ("ended", "failed"), ("started", None)]
            + [("ended", "done")],
        )
        self.assertEqual(self.lines()[0]["driver"], "mssql-python")
        with mock.patch.object(page.drivers.Driver, "is_installed", return_value=True):
            self.page.install({"driver": "sqlserver"})
        self.assertEqual(len(self.lines()), 4)
        with self.assertRaisesRegex(PageError, "no such driver"):
            self.page.install({"driver": "azure"})

    def test_one_without_its_driver_is_not_tested_until_it_is_there(self) -> None:
        self.connect(SQL, "sqlserver")
        self.assertTrue(self.shown("dw-dev")["password"])
        with self.assertRaisesRegex(PageError, "is not installed"):
            self.page.test({"was": "dw-dev"})
        installed = mock.patch.object(
            page.drivers.Driver, "is_installed", return_value=True
        )
        with installed, mock.patch.object(page.apart, "run") as runs:
            runs.return_value = Outcome("done")
            self.page.test({"was": "dw-dev"})
        python = runs.call_args.args[4]
        self.assertTrue(python.is_relative_to(self.here.drivers / "mssql-python"))

    def test_a_look_that_fails_finds_nothing_and_says_why(self) -> None:
        outcome = Outcome("failed", "nobody is signed in")
        with mock.patch.object(page.apart, "run", return_value=outcome):
            said = self.page.find({"type": "azure"})
        self.assertEqual(said, {"why": "nobody is signed in", "found": []})
        for kind in ("host", "other", ""):
            with self.subTest(kind), self.assertRaisesRegex(PageError, "nothing to"):
                self.page.find({"type": kind})

    def test_one_that_fails_says_why_and_still_counts_as_tested(self) -> None:
        self.connect(WEB_CHECK.replace("pypi.org", "dies.example.com"))
        self.assertEqual(self.page.test({"was": "web-check"})["outcome"], "failed")
        shown = self.shown()
        self.assertEqual((shown["tested"], shown["worked"]), ("failed", None))
        self.assertIn("ended before it answered", shown["why"])

    def test_changed_since_it_counts_as_not_tested(self) -> None:
        self.connect(WEB_CHECK)
        self.page.test({"was": "web-check"})
        self.connect(WEB_CHECK.replace("pypi.org", "other.example.com"))
        self.assertIsNone(self.shown()["tested"])

    def test_one_that_cannot_be_used_runs_nothing(self) -> None:
        self.connect(WEB_CHECK + "paused = true\n")
        for name in ("web-check", "nobody", None):
            with self.subTest(name), self.assertRaises(PageError):
                self.page.test({"was": name})
        self.assertFalse(self.here.activity.exists())

    def test_only_one_runs_at_a_time(self) -> None:
        self.connect(WEB_CHECK)
        running, let_go = threading.Event(), threading.Event()

        def test(*_: object, **__: object) -> Outcome:
            running.set()
            let_go.wait(10)
            return Outcome("done")

        with mock.patch.object(self.page, "_run", test):
            first = threading.Thread(target=self.page.test, args=[{"was": "web-check"}])
            first.start()
            self.assertTrue(running.wait(10))
            with self.assertRaisesRegex(PageError, "is running: wait"):
                self.page.test({"was": "web-check"})
            let_go.set()
            first.join(10)
            self.assertEqual(self.page.test({"was": "web-check"})["outcome"], "done")


if __name__ == "__main__":
    unittest.main()
