"""Why a run of Data Factory did not go well: from it, down to the first error.

A pipeline that calls another only says that something inside failed, so each run has to
be followed into the one it started. Nothing of this is of one pipeline: it goes by what
Data Factory answers of any run.
"""

import json
import re
import time
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from base import limit
from base.systems import Outcome
from systems.azure import arguments, cli, session

# What is left of a request's time, so that what was found by then is told.
_TO_TELL_SECONDS = 30
# Data Factory looks by when a thing was last written, which may be after the run ended.
_MARGIN = timedelta(minutes=15)
# What goes back into a command, of what Data Factory answered.
_RUN = re.compile(r"[0-9A-Za-z-]{1,64}")
_WENT_WELL = ("Succeeded", "Skipped")
_CALLS_ANOTHER = "ExecutePipeline"
_MAX_TEXT = 50 * 1024


def why(given: dict[str, list[str]], ran: list[dict[str, Any]]) -> Outcome:
    """Says what went wrong in a run, in those it called, and in the ones below.

    Args:
        given: the options of the request, once it has passed.
        ran: where each command that runs is added, for the activity.
    """
    run, look = given["--run-id"][0], _Look(given, ran)
    try:
        return look.told(look.run(run))
    except _NotReadError as exc:
        return Outcome("failed", str(exc), ran=ran)


class _NotReadError(Exception):
    """Data Factory did not say it, with the reason."""


def _until() -> float:
    return time.monotonic() + limit.left(_TO_TELL_SECONDS)


@dataclass
class _Look:
    """One look at a run, with what could not be looked at."""

    given: dict[str, list[str]]
    ran: list[dict[str, Any]]
    until: float = field(default_factory=_until)
    missing: list[str] = field(default_factory=list)

    def run(self, run: str) -> dict[str, Any]:
        """Returns what there is to say of a run, and of those it called.

        Raises:
            _NotReadError: nothing can be said of this one.
        """
        one = self._read("pipeline-run show", run)
        # One that was called may go on after the one that called it, so each has its
        # own time to look at.
        ended = _when(one["runEnd"])
        # One that was cancelled in the queue never began.
        began = _when(one["runStart"]) if one["runStart"] else ended
        window = [
            *("--last-updated-after", _written(began - _MARGIN)),
            *("--last-updated-before", _written(ended + _MARGIN)),
        ]
        said = {
            "pipeline": one["pipelineName"],
            "run": run,
            "status": one["status"],
            "began": one["runStart"],
            "ended": one["runEnd"],
            "started_by": (one.get("invokedBy") or {}).get("name"),
            "parameters": one.get("parameters"),
            "message": one.get("message"),
            **self._inside(run, window),
        }
        return _with_something(said)

    def _inside(self, run: str, window: list[str]) -> dict[str, Any]:
        """Returns how the activities of a run ended, and those that did not do it well.

        One that has not ended is among them, since a run may be stuck there.
        """
        each = sorted(
            self._activities(run, window), key=lambda x: x["activityRunStart"] or ""
        )
        ended: dict[str, Counter[str]] = {}
        alike: dict[tuple[str, ...], list[dict[str, Any]]] = {}
        for one in each:
            ended.setdefault(one["activityName"], Counter())[one["status"]] += 1
            if one["status"] not in _WENT_WELL:
                error = json.dumps(_error(one), sort_keys=True)
                kind = (one["activityName"], one["status"], error)
                alike.setdefault(kind, []).append(one)
        return {
            "activities": dict(Counter(one["status"] for one in each)),
            "did_not_end_well": [
                self._one(same, ended[name]) for (name, *_), same in alike.items()
            ],
            # That each of these began is all that is known of it here.
            "called_and_not_looked_at": [
                {"pipeline": called[0], "run": called[1]}
                for called in map(_called, filter(_may_not_have_waited, each))
                if called
            ],
        }

    def _one(self, same: list[dict[str, Any]], ended: Counter[str]) -> dict[str, Any]:
        """Returns the last of the activities that ended in the same way."""
        one = same[-1]
        said = {
            "activity": one["activityName"],
            "type": one["activityType"],
            "status": one["status"],
            "began": one["activityRunStart"],
            "ended": one["activityRunEnd"],
            "error": _error(one),
        }
        if len(same) > 1:
            said["times"] = len(same)
        if ended.total() > len(same):
            # One that was tried again, or of a loop: its others may have gone well.
            said["all_of_this_activity"] = dict(ended)
        called = [x for x in map(_called, same) if x]
        if called:
            said["called"] = self._below(*called[-1])
            # They said the same, and may not have failed for the same reason below.
            said["called_too_and_not_looked_at"] = [run for _, run in called[:-1]]
        else:
            said |= {"input": one.get("input"), "output": one.get("output")}
        return _with_something(said)

    def _below(self, pipeline: str, run: str) -> dict[str, Any]:
        """Returns what `run` does, or only its name if nothing can be said of it."""
        try:
            return self.run(run)
        except _NotReadError as exc:
            self.missing.append(f"{run}: {exc}")
            return {"pipeline": pipeline, "run": run}

    def _activities(self, run: str, window: list[str]) -> Iterator[dict[str, Any]]:
        """Gives every activity of a run, page by page."""
        more: list[str] = []
        while True:
            try:
                page = self._read(
                    "activity-run query-by-pipeline-run", run, *window, *more
                )
            except _NotReadError as exc:
                self.missing.append(f"activities of {run}: {exc}")
                return
            yield from page["value"]
            # A page may come with nothing in it and have more after it.
            if not page.get("continuationToken"):
                return
            arguments.check_text(page["continuationToken"])
            more = [f"--continuation-token={page['continuationToken']}"]

    def _read(self, command: str, run: str, *more: str) -> dict[str, Any]:
        if time.monotonic() > self.until:
            raise _NotReadError("there was no time for it")
        # With the =, so that no name is taken for another option.
        options = ("--resource-group", "--factory-name", "--subscription")
        where = [f"{option}={self.given[option][0]}" for option in options]
        asked = ["datafactory", *command.split(), *where, f"--run-id={run}", *more]
        read = cli.run([*asked, "-o", "json"])
        self.ran.append(read.line)
        if read.code:
            raise _NotReadError(session.why(read))
        return json.loads(read.text)

    def told(self, said: dict[str, Any]) -> Outcome:
        """Returns the answer, cut where it is too long, with what is missing in it."""
        missing = self.missing
        text = json.dumps(said, ensure_ascii=False, indent=1)
        if len(text) > _MAX_TEXT:
            missing = [*missing, "the input and output of each activity: too long"]
            text = json.dumps(_shorter(said), ensure_ascii=False, indent=1)
        if len(text) > _MAX_TEXT:
            missing = [*missing, f"what follows the first {_MAX_TEXT:,} characters"]
        if not missing:
            return Outcome("done", text=text, ran=self.ran)
        left = (
            f"this is not all. Missing: {'; '.join(missing)}. Ask for it with"
            " datafactory activity-run query-by-pipeline-run, or with why and the run"
            " below"
        )
        return Outcome("done", left, text[:_MAX_TEXT], self.ran)


def _with_something(said: dict[str, Any]) -> dict[str, Any]:
    return {key: each for key, each in said.items() if each}


def _error(one: dict[str, Any]) -> Any:
    """Returns the error of an activity, if it has one.

    One that went well, or goes on, has only its own name there.
    """
    said = one.get("error")
    if not isinstance(said, dict):
        return said
    error = _with_something(said)
    return error if set(error) - {"target"} else None


def _called(one: dict[str, Any]) -> tuple[str, str] | None:
    """Returns the pipeline that an activity called and its run, if it did."""
    output = one.get("output")
    if one["activityType"] != _CALLS_ANOTHER or not isinstance(output, dict):
        return None
    run = output.get("pipelineRunId")
    if not isinstance(run, str) or not _RUN.fullmatch(run):
        return None
    return output.get("pipelineName"), run


def _may_not_have_waited(one: dict[str, Any]) -> bool:
    """Says whether an activity may have gone well while what it called did not."""
    given = one.get("input")
    waited = isinstance(given, dict) and given.get("waitOnCompletion") is True
    return one["status"] in _WENT_WELL and not waited


def _when(said: str | None) -> datetime:
    """Returns a moment that Data Factory says, or now for what has not come yet."""
    return datetime.fromisoformat(said) if said else datetime.now(UTC)


def _written(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _shorter(run: dict[str, Any]) -> dict[str, Any]:
    """Returns what is said of a run without what each activity was given and gave."""
    short = [
        {
            key: _shorter(each) if key == "called" else each
            for key, each in one.items()
            if key not in ("input", "output")
        }
        for one in run.get("did_not_end_well", [])
    ]
    return _with_something(run | {"did_not_end_well": short})
