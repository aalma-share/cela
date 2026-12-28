"""Why a run of Data Factory failed is looked for in every run that it called."""

import json
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest import mock

from systems.azure import check, factory
from tests.systems.azure.test_run import OWN, WithAStandIn

ASKED = f"{check.WHY} -g G --factory-name F --run-id"
INNER = "Activity failed because an inner activity failed"


def a_run(name: str, status: str = "Failed", **more: Any) -> dict[str, Any]:
    return {
        "pipelineName": name,
        "status": status,
        "runStart": "2026-01-02T03:00:00.123456+00:00",
        "runEnd": "2026-01-02T04:00:00+00:00",
        "invokedBy": {"name": "daily"},
        "parameters": {},
        "message": None,
        **more,
    }


def activity(
    name: str, status: str, at: int = 0, said: str = "", **more: Any
) -> dict[str, Any]:
    return {
        "activityName": name,
        "activityType": "Copy",
        "status": status,
        "activityRunStart": f"2026-01-02T03:{at:02}:00+00:00",
        "activityRunEnd": f"2026-01-02T03:{at:02}:30+00:00",
        "error": {"errorCode": "", "message": said, "target": name},
        "input": {},
        "output": {},
        **more,
    }


def call(run: str, at: int = 0) -> dict[str, Any]:
    return activity(
        "Call",
        "Failed",
        at,
        INNER,
        activityType="ExecutePipeline",
        input={"waitOnCompletion": True},
        output={"pipelineRunId": run, "pipelineName": f"of {run}"},
    )


class AFactory(WithAStandIn):
    """One with the runs that each test says, in the pages that it says."""

    def has(
        self,
        runs: dict[str, dict[str, Any] | str] | None = None,
        /,
        **pages: list[list[dict[str, Any]]] | str,
    ) -> None:
        """Puts the activities of each run, and the runs that are not like any other."""
        self.says()
        for run, each in pages.items():
            one = (runs or {}).get(run) or a_run(f"of {run}")
            if isinstance(one, str):
                self.answers("pipeline-run show", run, "", one)
                continue
            self.answers("pipeline-run show", run, json.dumps(one))
            asks = "activity-run query-by-pipeline-run"
            window = self.window(one["runStart"], one["runEnd"])
            if isinstance(each, str):
                self.answers(asks, run, "", each, window)
                continue
            for at, page in enumerate(each):
                more = f"next-{at + 1}" if at + 1 < len(each) else None
                answer = json.dumps({"value": page, "continuationToken": more})
                token = f" --continuation-token=next-{at}" if at else ""
                self.answers(asks, run, answer, "", window + token)
        self.write()

    def answers(
        self, command: str, run: str, text: str, wrong: str = "", more: str = ""
    ) -> None:
        where = f"--resource-group=G --factory-name=F --subscription={OWN}"
        line = f"datafactory {command} {where} --run-id={run}{more}"
        # The stand-in goes by the first that fits, so the longest is first.
        self.said = {line: (text, wrong, 1 if wrong else 0)} | self.said

    def window(self, began: str | None, ended: str | None) -> str:
        if ended is None:
            return ""
        began = began or ended
        margin, form = timedelta(minutes=15), "%Y-%m-%dT%H:%M:%S.%fZ"
        after = datetime.fromisoformat(began) - margin
        before = datetime.fromisoformat(ended) + margin
        return (
            f" --last-updated-after {after.strftime(form)}"
            f" --last-updated-before {before.strftime(form)}"
        )

    def why(self, run: str = "top") -> tuple[Any, Any]:
        ended = self.run_it(f"{ASKED} {run}")
        return ended, json.loads(ended.text) if ended.text else None


class Why(AFactory):
    def test_it_goes_down_to_the_error_whoever_called_it(self) -> None:
        copy = activity("Load", "Failed", 9, "Invalid column", input={"a": "été"})
        self.has(
            {"top": a_run("Master")},
            top=[[activity("Look", "Succeeded"), call("mid", 5)]],
            mid=[[activity("Wait", "Skipped"), call("leaf", 7)]],
            leaf=[[copy]],
        )
        ended, said = self.why()
        self.assertEqual((ended.outcome, ended.why), ("done", None))
        self.assertEqual(
            (said["pipeline"], said["run"], said["started_by"]),
            ("Master", "top", "daily"),
        )
        self.assertEqual(said["activities"], {"Succeeded": 1, "Failed": 1})
        [first] = said["did_not_end_well"]
        self.assertEqual(first["called"]["pipeline"], "of mid")
        # What it was given says nothing that the one below does not.
        self.assertNotIn("input", first)
        [second] = first["called"]["did_not_end_well"]
        [last] = second["called"]["did_not_end_well"]
        self.assertEqual(
            (last["activity"], last["error"]["message"], last["input"]),
            ("Load", "Invalid column", {"a": "été"}),
        )
        # Who is signed in, and three runs with the activities of each.
        self.assertEqual([x["exit"] for x in ended.ran], [0] * 7)

    def test_an_empty_page_is_not_the_end(self) -> None:
        pages = [[], [activity("A", "Succeeded")], [activity("B", "Failed", 1, "no")]]
        self.has(top=pages)
        ended, said = self.why()
        self.assertIsNone(ended.why)
        self.assertEqual(said["activities"], {"Succeeded": 1, "Failed": 1})
        self.assertEqual(said["did_not_end_well"][0]["activity"], "B")

    def test_the_same_error_comes_once_and_another_one_too(self) -> None:
        each = [activity("Each", "Failed", at, "timeout") for at in (3, 1, 2)]
        each += [activity("Each", "Failed", 4, "no such file")]
        each += [activity("Each", "Succeeded", 5), activity("One", "Failed", 6, "x")]
        self.has(top=[each])
        first, second, third = self.why()[1]["did_not_end_well"]
        self.assertEqual((first["times"], first["began"][14:16]), (3, "03"))
        self.assertEqual(first["all_of_this_activity"], {"Failed": 4, "Succeeded": 1})
        self.assertEqual(second["error"]["message"], "no such file")
        self.assertNotIn("times", second)
        self.assertNotIn("all_of_this_activity", third)

    def test_of_several_calls_alike_it_follows_one_and_names_the_others(self) -> None:
        calls = [call("one", 1), call("two", 3), call("three", 2)]
        last = [activity("Load", "Failed", 4, "no")]
        self.has(top=[calls], two=[last])
        ended, said = self.why()
        self.assertIsNone(ended.why)
        [one] = said["did_not_end_well"]
        self.assertEqual((one["times"], one["called"]["run"]), (3, "two"))
        self.assertEqual(one["called_too_and_not_looked_at"], ["one", "three"])

    def test_a_call_that_never_began_the_other_has_no_run_to_follow(self) -> None:
        for output in (None, {}, "x", ["x"]):
            never = {**call("mid"), "output": output}
            self.has(top=[[never]])
            [one] = self.why()[1]["did_not_end_well"]
            self.assertEqual(one["input"], {"waitOnCompletion": True})
            self.assertNotIn("called", one)

    def test_one_that_was_called_is_looked_at_in_its_own_time(self) -> None:
        # It went on when the one that called it was cancelled, and failed later.
        later = {"runStart": "2026-01-02T03:50:00+00:00"}
        later |= {"runEnd": "2026-01-02T09:00:00+00:00"}
        full = activity("Load", "Failed", 1, "disk full")
        self.has({"mid": a_run("M", **later)}, top=[[call("mid")]], mid=[[full]])
        below = self.why()[1]["did_not_end_well"][0]["called"]
        self.assertEqual(below["ended"], later["runEnd"])
        self.assertEqual(below["did_not_end_well"][0]["error"]["message"], "disk full")

    def test_one_that_failed_before_any_activity_says_it_itself(self) -> None:
        self.has(
            {"mid": a_run("M", message="parameter z is missing")},
            top=[[call("mid")]],
            mid=[[]],
        )
        below = self.why()[1]["did_not_end_well"][0]["called"]
        self.assertEqual(below["message"], "parameter z is missing")

    def test_one_that_may_not_have_been_waited_for_is_named(self) -> None:
        well = {**call("mid"), "status": "Succeeded", "error": None}
        named = [{"pipeline": "of mid", "run": "mid"}]
        for given, expected in (
            ({"waitOnCompletion": True}, None),
            ({"waitOnCompletion": False}, named),
            ({}, named),
            (None, named),
            ("x", named),
        ):
            self.has(top=[[well | {"input": given}]])
            said = self.why()[1]
            self.assertEqual(said.get("called_and_not_looked_at"), expected)

    def test_one_that_never_began_is_looked_at_when_it_ended(self) -> None:
        gone = a_run("P", "Cancelled", runStart=None)
        self.has({"top": gone}, top=[[]])
        ended, said = self.why()
        self.assertEqual((ended.why, said["status"]), (None, "Cancelled"))

    def test_an_error_of_any_shape_is_shown(self) -> None:
        detail = {"errorCode": "2108", "message": "", "target": "A", "details": "why"}
        for error, shown in (
            (detail, {"errorCode": "2108", "target": "A", "details": "why"}),
            ("a text", "a text"),
            (["a", 1], ["a", 1]),
            (7, 7),
        ):
            other = activity("B", "Failed", 2, "no")
            self.has(top=[[activity("A", "Failed", 1, error=error), other]])
            first, second = self.why()[1]["did_not_end_well"]
            self.assertEqual(first["error"], shown)
            self.assertEqual(second["error"]["message"], "no")
        # What is not the same is not told as one.
        codes = [activity("A", "Failed", error=detail | {"errorCode": x}) for x in "12"]
        self.has(top=[codes])
        self.assertEqual(len(self.why()[1]["did_not_end_well"]), 2)

    def test_one_that_goes_on_is_said_where_it_is(self) -> None:
        now = activity("Long", "InProgress", 2, activityRunEnd=None)
        self.has({"top": a_run("P", "InProgress", runEnd=None)}, top=[[now]])
        [one] = self.why()[1]["did_not_end_well"]
        self.assertEqual((one["activity"], one["status"]), ("Long", "InProgress"))
        self.assertNotIn("error", one)

    def test_one_that_went_well_says_so(self) -> None:
        self.has({"top": a_run("P", "Succeeded")}, top=[[activity("A", "Succeeded")]])
        ended, said = self.why()
        self.assertEqual((ended.outcome, said["status"]), ("done", "Succeeded"))
        self.assertNotIn("did_not_end_well", said)

    def test_what_could_not_be_looked_at_is_said(self) -> None:
        self.has(top=[[call("mid")]], mid="ERROR: (TooMany) wait\n")
        ended, said = self.why()
        self.assertEqual(ended.outcome, "done")
        self.assertIn("not all. Missing: activities of mid: ERROR: (TooM", ended.why)
        self.assertEqual(said["did_not_end_well"][0]["called"]["pipeline"], "of mid")
        self.has({"mid": "ERROR: (Gone) no\n"}, top=[[call("mid")]], mid=[[]])
        ended, said = self.why()
        self.assertIn("this is not all. Missing: mid: ERROR: (Gone) no.", ended.why)
        self.assertEqual(
            said["did_not_end_well"][0]["called"], {"pipeline": "of mid", "run": "mid"}
        )
        self.has(top=[[call("mid")]], mid=[[]])
        clock = SimpleNamespace(monotonic=iter((0, 1, 2, 999)).__next__)
        with mock.patch.object(factory, "time", clock):
            self.assertIn("mid: there was no time for it.", self.why()[0].why)

    def test_what_is_too_long_goes_without_what_each_was_given(self) -> None:
        long = activity("A", "Failed", 1, "no", input={"x": "y" * 60_000})
        given = {"input": "/landing", "day": "1"}
        self.has(
            {"mid": a_run("M", parameters=given)}, top=[[call("mid")]], mid=[[long]]
        )
        ended, said = self.why()
        self.assertIn("the input and output of each activity", ended.why)
        below = said["did_not_end_well"][0]["called"]
        self.assertEqual(below["parameters"], given)
        self.assertEqual(below["did_not_end_well"][0]["error"]["message"], "no")
        self.assertNotIn("input", below["did_not_end_well"][0])
        many = [activity("A", "Failed", 1, f"{at} {'y' * 999}") for at in range(60)]
        self.has(top=[many])
        ended = self.run_it(f"{ASKED} top")
        self.assertIn("what follows the first 51,200", ended.why)
        self.assertEqual(len(ended.text), 51_200)

    def test_a_run_that_is_not_there_says_what_azure_said(self) -> None:
        wrong = "ERROR: (BadRequest) it does not exist\n"
        self.says(datafactory=("", wrong, 1))
        ended, _ = self.why()
        self.assertEqual((ended.outcome, ended.text), ("failed", None))
        self.assertIn("it does not exist", ended.why)

    def test_with_no_extension_it_says_how_to_have_it(self) -> None:
        wrong = "ERROR: 'datafactory' is misspelled or not recognized by the system.\n"
        self.says(datafactory=("", wrong, 2))
        for line in (f"{ASKED} top", "datafactory list"):
            ended = self.run_it(line)
            self.assertEqual(ended.outcome, "failed")
            self.assertIn("az extension add --name datafactory", ended.why)
        # It is there, but of another version.
        wrong = "ERROR: 'why-not' is misspelled or not recognized by the system.\n"
        self.says(datafactory=("", wrong, 2))
        self.assertIn("why-not", self.run_it("datafactory list").why)
