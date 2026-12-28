"""Reads the Airflow of a server, and changes nothing in it. Cela never imports this.

It runs on the server, given by its standard input to the Python that Airflow is
installed in. Airflow's own command line is run from here too, and not by itself: with
each command it writes a line in Airflow's audit log and, when its settings are not
those of the services, it may write how the logs are named. Here it does neither, and
every session of the database is one that the database itself holds to only reading.

Written for Airflow 3.
"""

import difflib
import json
import logging
import os
import re
import shlex
import signal
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, NoReturn

ONLY_READS = {
    "postgresql": "SET default_transaction_read_only = on",
    "mysql": "SET SESSION TRANSACTION READ ONLY",
    "sqlite": "PRAGMA query_only = ON",
}
# Of a log, in why: how many errors, how many lines before them, and how many places of
# the code in each error.
MOST_ERRORS, LAST_LINES, MOST_FRAMES = 10, 15, 6
MOST_TASKS = MOST_LATER = 10


def main(args: list[str]) -> None:
    # As any other command, it ends with no word when head has had enough.
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    logging.disable(logging.CRITICAL)
    # Where in Airflow's own code it went wrong says nothing to whoever asked.
    sys.excepthook = lambda kind, error, _: print(
        f"{kind.__name__}: {error}", file=sys.stderr
    )
    take_the_environment()
    # It writes some of its log among what it answers.
    os.environ["AIRFLOW__LOGGING__LOGGING_LEVEL"] = "CRITICAL"
    hold_to_reading()
    name, *rest = args
    if name == "cli":
        own_command_line(rest)
        return
    from airflow.settings import engine
    from sqlalchemy.orm import Session

    # Not Airflow's own, which it closes by itself each time it reads a log.
    with Session(engine) as session:
        sys.exit({"overview": overview, "why": why, "log": log}[name](session, *rest))


def take_the_environment() -> None:
    """Takes what the services are given, so that this reads the Airflow they run."""
    services = os.environ.pop("SERVICES", "")
    for line in services.splitlines():
        kind, _, value = line.partition("=")
        if kind == "Environment":
            for each in shlex.split(value):
                take(*each.split("=", 1))
        elif kind == "EnvironmentFiles":
            file = Path(value.partition(" (")[0])
            if os.access(file, os.R_OK):
                for each in re.findall(r"(?m)^\s*(\w+)=(.*?)\s*$", file.read_text()):
                    take(*each)
            elif os.path.exists(file) or "ignore_errors=no" in value:
                # Without them this could read the database of another Airflow.
                stop(f"this user may not read {file}, the settings of its services")
    home = Path(os.environ.setdefault("AIRFLOW_HOME", str(Path.home() / "airflow")))
    if not (home / "airflow.cfg").is_file():
        # Airflow would make one, in a folder that nobody uses.
        stop(f"there is no airflow.cfg in {home}, which is where Airflow would look")


def take(name: str, value: str = "") -> None:
    """Takes one variable, with its quotes off as systemd takes them."""
    if name not in ("PATH", "HOME", "PWD"):
        if len(value) > 1 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        os.environ[name] = value
    if name == "PYTHONPATH":
        sys.path += value.split(":")


def hold_to_reading() -> None:
    """Has the database refuse any change, whatever is asked of it from here."""
    from sqlalchemy import event
    from sqlalchemy.engine import Engine

    @event.listens_for(Engine, "connect")
    def only_read(connection: Any, _record: Any) -> None:
        from airflow.settings import engine

        cursor = connection.cursor()
        cursor.execute(ONLY_READS[engine.dialect.name])
        cursor.close()
        # What is set in a transaction that is undone would be undone with it.
        connection.commit()

    from airflow.settings import engine

    file = engine.url.database or ""
    if engine.dialect.name == "sqlite" and not os.path.exists(file):
        # To open it would make an empty one.
        stop(f"there is no database in {file}, which is where its settings say")


def own_command_line(args: list[str]) -> None:
    """Runs a command of Airflow's own."""
    from airflow.__main__ import main as run
    from airflow.utils import cli_action_loggers, db

    vars(cli_action_loggers)["__pre_exec_callbacks"].clear()
    db.synchronize_log_template = lambda **_: None
    sys.argv = ["airflow", *args]
    run()


def overview(session: Any, *args: str) -> None:
    """Prints the DAGs there are: paused or not, when they run and how the last went."""
    from airflow.models import DagModel, DagRun
    from sqlalchemy import func, select

    asked = [x for x in args if not x.startswith("--")]
    last = select(DagRun.dag_id, func.max(DagRun.run_after).label("at"))
    last = last.group_by(DagRun.dag_id).subquery()
    both = (DagRun.dag_id == last.c.dag_id) & (DagRun.run_after == last.c.at)
    runs = {x.dag_id: x for x in session.scalars(select(DagRun).join(last, both))}
    heads = ("dag", "paused", "schedule", "next run", "last run", "state", "file")
    print(*heads, sep="\t")
    dags = select(DagModel).where(DagModel.is_stale.is_(False))
    none = True
    for dag in session.scalars(dags.order_by(DagModel.dag_id)):
        run = runs.get(dag.dag_id)
        if (
            (asked and not any(x.lower() in dag.dag_id.lower() for x in asked))
            or ("--failed" in args and (run is None or run.state != "failed"))
            or ("--paused" in args and not dag.is_paused)
            or ("--active" in args and dag.is_paused)
        ):
            continue
        none = False
        paused = "paused" if dag.is_paused else "active"
        state = str(run.state) if run else "never ran"
        if dag.has_import_errors:
            state += ", and its file does not load now"
        schedule = dag.timetable_summary
        schedule = "only by hand" if schedule in (None, "None") else schedule
        ran = at(run.run_after) if run else ""
        next_one = at(dag.next_dagrun_create_after)
        print(dag.dag_id, paused, schedule, next_one, ran, state, dag.fileloc, sep="\t")
    if none:
        print("no DAG is like that: a name here is any part of it, and takes no *")


def why(session: Any, name: str, run_id: str | None = None) -> None:
    """Prints why a run failed: what each failed task said, and what never ran."""
    from airflow.models import DagRun
    from sqlalchemy import select

    dag = the_dag(session, name)
    runs = select(DagRun).where(DagRun.dag_id == name).order_by(DagRun.run_after.desc())
    if run_id:
        run = the_run(session, name, run_id)
    else:
        run = session.scalars(runs.where(DagRun.state == "failed").limit(1)).first()
    if dag.has_import_errors:
        print("its file does not load now: airflow dags list-import-errors says why")
    if run is None:
        last = list(session.scalars(runs.limit(5)))
        print(f"no run of {name} that is kept has failed", end="")
        print(". Its last ones:" if last else ", and none is kept at all")
        for each in last:
            print(f"  {each.run_id}  {each.state}")
        return
    print(f"run: {run.run_id}" + ("" if run_id else ", the last one that failed"))
    print(f"state: {run.state}, {took(run)}")
    tasks = sorted(run.task_instances, key=lambda x: x.start_date or run.run_after)
    states = Counter(x.state or "not started" for x in tasks)
    print("tasks:", ", ".join(f"{count} {state}" for state, count in states.items()))
    ran_after(session, runs.where(DagRun.run_after > run.run_after))
    failed = [x for x in tasks if x.state == "failed"]
    if run.state == "failed" and not failed:
        print("no task of it failed: it may have passed its time, or been marked so")
    for task in failed[:MOST_TASKS]:
        one_that_failed(task)
    if len(failed) > MOST_TASKS:
        print(f"\nand {len(failed) - MOST_TASKS} more that failed")
    stopped = [x.task_id for x in tasks if x.state == "upstream_failed"]
    if stopped:
        print("\ndid not run, because of one before them:", ", ".join(stopped))


def ran_after(session: Any, runs: Any) -> None:
    """Prints how the runs after one went, the newest first."""
    from sqlalchemy import func, select

    for run in session.scalars(runs.limit(MOST_LATER)):
        print(f"after it: {run.run_id}  {run.state}")
    count = session.scalar(select(func.count()).select_from(runs.subquery()))
    if count > MOST_LATER:
        print(f"and {count - MOST_LATER} more between it and those")


def one_that_failed(task: Any) -> None:
    """Prints what one failed task said."""
    print(f"\nfailed: {called(task)}, {task.operator}, {took(task)}")
    print(f"  try {task.try_number}, and it had {task.max_tries + 1} in all")
    said, sources = records(task, task.try_number)
    wrong = [x for x in said if x.get("level") in ("error", "critical")]
    for record in wrong[-MOST_ERRORS:]:
        print(indented(told(record, short=True)))
    before = said[: said.index(wrong[0])] if wrong else said
    if before:
        print("  the last it said" + (" before the first error:" if wrong else ":"))
        for record in before[-LAST_LINES:]:
            print(indented(told(record)))
    if not said:
        print("  it left no log:", "; ".join(sources) or "nobody says where")
        return
    errors = f"{len(wrong)} errors" if len(wrong) != 1 else "1 error"
    if len(wrong) > MOST_ERRORS:
        errors += f", and only the last {MOST_ERRORS} are here"
    print(f"  its log has {len(said)} lines, with {errors}. The whole of it:")
    copy = f" --map-index {task.map_index}" if task.map_index >= 0 else ""
    print(f"  airflow tasks log {task.dag_id} {task.run_id} {task.task_id}{copy}")


def log(session: Any, *args: str) -> None:
    """Prints the log of a task, one line for each thing it said."""
    # The options come first, each with its value.
    *options, name, run_id, task_id = args
    given = dict(zip(options[::2], options[1::2], strict=True))
    place = int(given.get("--map-index", -1))
    the_dag(session, name)
    run = the_run(session, name, run_id)
    tasks = [x for x in run.task_instances if x.task_id == task_id]
    if not tasks:
        there = sorted({x.task_id for x in run.task_instances})
        stop(f"that run has no task {task_id}. It has: {', '.join(there)}")
    found = [x for x in tasks if x.map_index == place]
    if not found:
        places = ", ".join(str(x.map_index) for x in tasks if x.map_index >= 0)
        if not places:
            stop(f"{task_id} has no copies: ask for it with no --map-index")
        stop(f"{task_id} ran several times: add --map-index and one of {places}")
    task = found[0]
    last = task.try_number
    number = int(given.get("--try", last))
    if "--try" in given and not 1 <= number <= last:
        stop(f"{called(task)} has no try {number}: its last is {last}")
    ran = task if number == last else one_before(session, task, number)
    said, sources = records(ran or task, number)
    print(f"{called(task)}, try {number} of {last},", end=" ")
    print(f"{ran.state}, {took(ran)}" if ran else "and when it ran is not kept")
    for source in sources:
        print(f"its log: {source}")
    for record in said:
        print(told(record))


def one_before(session: Any, task: Any, number: int) -> Any:
    """Returns a try of a task that was not the last, or None if it is not kept."""
    from airflow.models.taskinstancehistory import TaskInstanceHistory
    from sqlalchemy import select

    same = {x: getattr(task, x) for x in ("dag_id", "run_id", "task_id", "map_index")}
    tries = select(TaskInstanceHistory).filter_by(**same, try_number=number)
    return session.scalars(tries).first()


def records(task: Any, number: int) -> tuple[list[dict[str, Any]], list[str]]:
    """Returns what is in the log of one try of a task, and where it is kept."""
    from airflow.utils.log.log_reader import TaskLogReader

    said, sources, in_sources = [], [], False
    if not number:
        return said, ["it never started"]
    # What Airflow puts in each line, that a task may also give of another one.
    same = {x: getattr(task, x) for x in ("dag_id", "run_id", "task_id", "map_index")}
    same |= {"try_number": number, "ti_id": str(task.id)}
    # Where it is kept in parts, this one goes on until the last.
    for line in TaskLogReader().read_log_stream(task, number, {}):
        record = json.loads(line)
        text = record["event"]
        if not said and text.startswith("::group::Log message source"):
            in_sources = True
            sources += record.get("sources") or []
        elif in_sources:
            in_sources = text != "::endgroup::"
            sources += [text] if in_sources else []
        else:
            said.append(
                {x: y for x, y in record.items() if x not in same or y != same[x]}
            )
    return said, sources


def given(record: dict[str, Any]) -> dict[str, Any]:
    """Returns what was given with a message, without what Airflow puts by itself."""
    own = {"timestamp", "level", "event"}
    if errors(record):
        own.add("error_detail")
    # With its number, it is the line of code that wrote the message.
    if "lineno" in record:
        own |= {"filename", "lineno"}
    if re.match(r"(?:task|task\..*|airflow\..*)$", str(record.get("logger"))):
        own.add("logger")
    if str(record.get("ti")).startswith("RuntimeTaskInstance("):
        own.add("ti")
    return {x: y for x, y in record.items() if x not in own}


def errors(record: dict[str, Any]) -> list[dict[str, Any]]:
    """Returns the errors of one thing of a log, and not a text that a task gave."""
    found = record.get("error_detail")
    if not isinstance(found, list):
        return []
    whole = {"exc_type", "exc_value"}
    return found if all(isinstance(x, dict) and whole <= {*x} for x in found) else []


def told(record: dict[str, Any], short: bool = False) -> str:
    """Returns one thing of a log as it is read, with its errors and where they were."""
    level = record.get("level") or ""
    level = "" if level in ("", "info") else f"{level.upper()} "
    # Of 2026-01-02T03:04:05.678Z, the time.
    time = f"{record['timestamp'][11:19]} " if record.get("timestamp") else ""
    more = "".join(
        f" {name}={json.dumps(value, ensure_ascii=False)}"
        for name, value in given(record).items()
    )
    lines = [f"{time}{level}{record['event']}{more}"]
    for error in errors(record):
        lines += [f"  {x}" for x in told_error(error, short)]
    return "\n".join(lines)


def told_error(error: dict[str, Any], short: bool) -> list[str]:
    """Returns an error, where it was, and those that it has inside."""
    because = "because of " if error.get("is_cause") else ""
    lines = [f"{because}{error['exc_type']}: {error['exc_value']}"]
    lines += error.get("exc_notes") or []
    where = error.get("frames") or []
    if short:
        # Those of Airflow itself are the same for every task.
        own = [x for x in where if "/site-packages/airflow/" not in x["filename"]]
        where = (own or where)[-MOST_FRAMES:]
    lines += [f"  {x['filename']}:{x['lineno']} {x['name']}" for x in where]
    for several in error.get("exceptions") or []:
        for inside in several:
            lines += [f"  {x}" for x in told_error(inside, short)]
    return lines


def indented(text: str) -> str:
    return "\n".join(f"  {line}" for line in text.splitlines())


def the_dag(session: Any, name: str) -> Any:
    """Returns a DAG, or ends saying which look like it."""
    from airflow.models import DagModel
    from sqlalchemy import select

    if dag := session.get(DagModel, name):
        return dag
    names = list(session.scalars(select(DagModel.dag_id)))
    near = difflib.get_close_matches(name, names, n=5)
    near += [x for x in names if name.lower() in x.lower() and x not in near]
    say = f". These look like it: {', '.join(near[:10])}" if near else ""
    stop(f"there is no DAG {name}{say}. airflow dags overview says which there are")


def the_run(session: Any, name: str, run_id: str) -> Any:
    """Returns a run of a DAG, or ends saying which were the last ones."""
    from airflow.models import DagRun
    from sqlalchemy import select

    own = select(DagRun).where(DagRun.dag_id == name)
    if run := session.scalars(own.where(DagRun.run_id == run_id)).first():
        return run
    last = session.scalars(own.order_by(DagRun.run_after.desc()).limit(5))
    there = ", ".join(x.run_id for x in last) or "none"
    stop(f"{name} has no run {run_id}. Its last ones: {there}")


def called(task: Any) -> str:
    return f"{task.task_id}[{task.map_index}]" if task.map_index >= 0 else task.task_id


def took(what: Any) -> str:
    """Returns from when to when it ran."""
    if what.start_date is None:
        return "never started"
    ended = what.end_date or datetime.now(what.start_date.tzinfo)
    last = f"after {str(ended - what.start_date).partition('.')[0]}"
    end = f"ended at {at(what.end_date)}" if what.end_date else "it has not ended"
    return f"started at {at(what.start_date)}, {end}, {last}"


def at(time: datetime | None) -> str:
    return f"{time:%Y-%m-%d %H:%M:%S} UTC" if time else ""


def stop(why: str) -> NoReturn:
    print(why, file=sys.stderr)
    sys.exit(1)


if __name__ == "__main__":
    main(sys.argv[1:])
