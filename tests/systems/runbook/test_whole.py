"""A runbook from the page that approves it to the answer that the agent has."""

import json
import sys
import threading
import time
import unittest
from typing import Any
from unittest import mock

from base import apart, carry, drivers, files
from base.activity import Activity
from base.config import read_connections
from base.listing import listing
from base.lock import hold
from base.page.page import Page, PageError
from base.request import Answer, Request, new_id
from base.running import settle
from tests.machine import Machine, now
from tests.systems.azure import stand_in_az
from tests.systems.azure.test_run import account
from tests.systems.runbook.a_runbook import USES, make

DW = f"""[[connection]]
name = "dw-prod"
environment = "prod"
server = "{USES["server"]}"
database = "dw"
signs_in_as = "{USES["signs_in_as"]}"
"""
# As the real one, but for the Azure CLI, which reaches nothing.
START = (
    "import sys; sys.path.insert(0, sys.argv[1]);"
    " from systems.azure import cli; cli.program = lambda: {};"
    " from base.apart import main; main(sys.argv[2])"
)


class ARunbook(Machine):
    def setUp(self) -> None:
        super().setUp()
        self.connect(DW, "azuresql")
        said = {"account list": (json.dumps([account()]), "", 0)}
        (self.tmp / "says.json").write_text(json.dumps(said), encoding="utf-8")
        command = [sys.executable, stand_in_az.__file__, str(self.tmp)]
        start = START.format(repr(command))
        self.enterContext(mock.patch.object(apart, "_START", start))
        there = mock.patch.object(drivers.Driver, "is_installed", return_value=True)
        self.enterContext(there)
        self.file = make(self.tmp, "import sys\nprint('ran', *sys.argv[1:])\n")
        self.page = Page(self.here)
        self.addCleanup(self.page.lock.close)

    def given(self, **more: Any) -> dict[str, Any]:
        mark = self.page.state({})["marks"]["runbook"]
        return {"was": "rebuild", "mark": mark, **more}

    def save(self, **more: Any) -> None:
        new = {"type": "runbook", "name": "rebuild", "about": "Rebuilds the feed"}
        new |= {"file": str(self.file), "uses": "dw-prod", "was": None}
        self.page.save(self.given(**new | more))

    def approve(self) -> None:
        shown = self.page.runbook({"name": "rebuild"})
        self.page.approve(self.given(fingerprint=shown["fingerprint"]))

    def shown(self) -> dict[str, Any]:
        there = self.page.state({})["connections"]
        return next(x for x in there if x["name"] == "rebuild")

    def ask(self, *args: str, seconds: int | None = None) -> Answer:
        asked = Request(new_id(now()), "ask", args, "rebuild", None, seconds)
        return carry.carry(self.here, asked, time.monotonic())

    def test_it_runs_once_approved_and_not_before_nor_after_a_change(self) -> None:
        self.save()
        self.assertIn("has not approved it yet", self.shown()["unapproved"])
        answer = self.ask()
        self.assertEqual(answer.outcome, "refused")
        self.assertIn("has not approved it yet", answer.why)
        self.approve()
        self.assertIsNone(self.shown()["unapproved"])
        answer = self.ask("--feeds", "orders")
        self.assertEqual(
            (answer.outcome, answer.text), ("done", "ran --feeds orders\n")
        )
        received, started, ended = self.lines(answer.id)
        self.assertEqual(received["environment"], "prod")
        self.assertEqual(started["verdict"], ["RUN"])
        self.assertTrue(
            ended["ran"][-1]["command"].endswith("rebuild.py --feeds orders")
        )
        self.assertEqual(self.ask("--feeds", "x").outcome, "refused")
        make(self.tmp, "print('other')\n")
        answer = self.ask()
        self.assertEqual(answer.outcome, "refused")
        self.assertIn("one of its files changed", answer.why)
        self.assertIn("one of its files changed", self.shown()["unapproved"])

    def test_the_agent_is_told_how_to_ask_and_never_the_server(self) -> None:
        self.save()
        connections = read_connections(self.here)
        said = listing(self.here, connections, ("rebuild",))
        self.assertIn("may change: nothing", said)
        self.assertIn("cannot be used now: the owner has not approved it yet", said)
        self.approve()
        said = listing(self.here, read_connections(self.here), ("rebuild",))
        self.assertIn("  environment: prod\n", said)
        self.assertIn("  works with: dw-prod\n", said)
        self.assertIn("  may change: RUN\n", said)
        self.assertIn("  may take: 200 seconds.", said)
        self.assertIn("cela ask rebuild [--feeds <orders|returns>, up to 2]", said)
        self.assertNotIn(USES["server"], said)

    def test_an_approval_is_of_what_the_page_showed(self) -> None:
        self.save()
        shown = self.page.runbook({"name": "rebuild"})
        make(self.tmp, "print('other')\n")
        with self.assertRaisesRegex(PageError, "changed since the page showed"):
            self.page.approve(self.given(fingerprint=shown["fingerprint"]))
        self.file.write_text("run = ")
        with self.assertRaisesRegex(PageError, "changed since the page showed"):
            self.page.approve(self.given(fingerprint=shown["fingerprint"]))
        with self.assertRaises(PageError):
            self.page.approve(self.given(fingerprint=None))
        self.assertIn("has not approved it yet", self.shown()["unapproved"])

    def test_an_approval_stays_only_while_what_it_was_of_does(self) -> None:
        self.save()
        self.approve()
        self.page.pause(self.given(paused=True))
        self.page.pause(self.given(paused=False))
        self.save(was="rebuild", about="Other words")
        self.assertIsNone(self.shown()["unapproved"])
        # What the browser says of it counts for nothing.
        approved = self.shown()["settings"]["approved"]
        self.save(name="copy", approved=approved, allow=["RUN"])
        copy = read_connections(self.here).found["copy"]
        self.assertEqual((copy.allow, copy.settings["approved"]), ((), None))
        self.connect(DW + DW.replace("dw-prod", "dw-uat"), "azuresql")
        self.save(was="rebuild", uses="dw-uat")
        self.assertIn("has not approved it yet", self.shown()["unapproved"])
        # The same connection, that now goes to another place.
        self.approve()
        self.connect(
            (DW + DW.replace("dw-prod", "dw-uat")).replace('"dw"', '"other"'),
            "azuresql",
        )
        self.assertIn("the database that it works with", self.shown()["unapproved"])
        self.assertEqual(self.ask().outcome, "refused")

    def test_it_stops_with_the_connection_that_it_works_with(self) -> None:
        self.save()
        self.approve()
        for text, why in (
            (DW + "paused = true\n", "dw-prod, cannot be: it is paused"),
            (DW.replace("dw-prod", "dw-other"), "dw-prod, is not there"),
        ):
            self.connect(text, "azuresql")
            answer = self.ask()
            with self.subTest(why):
                self.assertEqual(answer.outcome, "refused")
                self.assertIn(why, answer.why)
                self.assertEqual(self.steps(answer.id), ["received", "ended"])
                with self.assertRaisesRegex(PageError, "cannot be tested"):
                    self.page.test({"was": "rebuild"})

    def test_its_test_in_the_page_runs_nothing_of_it(self) -> None:
        self.save()
        self.approve()
        ended = self.page.test({"was": "rebuild"})
        self.assertEqual(ended["outcome"], "done")
        self.assertIn("Nothing of it was run", ended["text"])
        self.assertEqual(self.shown()["tested"], "done")

    def test_it_has_its_own_time_and_the_agent_changes_nothing_of_it(self) -> None:
        self.save()
        self.approve()
        done = carry.Outcome("done")
        for asked, wanted in ((None, 200), (30, 200), (900, 200)):
            with (
                self.subTest(asked),
                mock.patch.object(carry.apart, "run", return_value=done) as run,
            ):
                began = time.monotonic()
                self.ask(seconds=asked)
                self.assertAlmostEqual(run.call_args.args[2] - began, wanted, delta=5)

    def test_after_one_that_was_cut_the_next_does_not_run_until_it_is_told(
        self,
    ) -> None:
        self.save()
        self.approve()
        activity, cut = Activity(self.here), new_id(now())
        activity.write("received", cut, connection="rebuild", request={})
        activity.write("started", cut, connection="rebuild", verdict=["RUN"])
        (self.here.running / cut).mkdir(parents=True)
        # Somebody else settles it first, as the page does, and tells no agent.
        with self.all_are_old():
            self.assertIn(cut, "".join(map(str, settle(self.here))))
            self.assertEqual(settle(self.here), [])
        # An open page looks at it in that same instant.
        look = hold(self.here.running / cut / "lock", "")
        timer = threading.Timer(0.2, look.close)
        timer.start()
        self.addCleanup(timer.join)
        answer = self.ask()
        self.assertEqual(answer.outcome, "refused")
        self.assertIn(cut, answer.why)
        self.assertIn("this one did not run", answer.why)
        self.assertEqual(self.steps(cut), ["received", "started", "ended"])
        self.assertEqual(self.lines(cut)[-1]["outcome"], "may have been applied")
        other = new_id(now())
        activity.write("received", other, connection="dw-prod", request={})
        (self.here.running / other).mkdir(parents=True)
        self.assertEqual(self.ask().outcome, "done")
        # Young, and of another connection: it is for who comes after.
        self.assertEqual(self.steps(other), ["received"])

    def test_one_whose_folder_cannot_be_deleted_is_told_once_too(self) -> None:
        self.save()
        self.approve()
        activity, cut = Activity(self.here), new_id(now())
        activity.write("received", cut, connection="rebuild", request={})
        activity.write("started", cut, connection="rebuild", verdict=["RUN"])
        (self.here.running / cut).mkdir(parents=True)
        with mock.patch.object(files, "remove_folder", side_effect=OSError):
            self.assertEqual(self.ask().outcome, "refused")
            self.assertEqual(self.ask().outcome, "done")
            self.assertEqual(self.ask().outcome, "done")
        self.assertEqual(self.ask().outcome, "done")
        self.assertFalse((self.here.running / cut).exists())

    def test_no_other_type_has_anything_to_approve(self) -> None:
        with self.assertRaisesRegex(PageError, "runs nothing that is approved"):
            self.page.runbook({"name": "dw-prod"})


if __name__ == "__main__":
    unittest.main()
