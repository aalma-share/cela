"""What reads an Airflow takes the settings of its services, and tells a log well.

What asks Airflow itself is proven with a real one, and not here.
"""

import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest import mock

from base.systems import FOLDER


def load() -> ModuleType:
    """Returns the program, which is no module of Cela's."""
    path = FOLDER / "linux" / "on_the_server" / "airflow_reads.py"
    spec = importlib.util.spec_from_file_location("airflow_reads", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


READS = load()
AT = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)


class TheSettings(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.here = Path(tmp.name)
        (self.here / "airflow.cfg").touch()
        home = dict.fromkeys(("HOME", "USERPROFILE"), str(self.here))
        self.enterContext(mock.patch.dict(os.environ, home, clear=True))
        self.enterContext(mock.patch.object(sys, "path", list(sys.path)))

    def taken(self, *lines: str) -> dict[str, str]:
        os.environ["SERVICES"] = "\n".join(lines)
        os.environ["AIRFLOW_HOME"] = str(self.here)
        READS.take_the_environment()
        return dict(os.environ)

    def test_those_of_a_service_and_of_its_file_are_taken(self) -> None:
        file = self.here / "airflow.env"
        file.write_text("# x\nA=1\nB=\"two words\"\n  C='3'  \nD=\n", encoding="utf-8")
        taken = self.taken(
            'Environment=E=5 "F=six words" PATH=/nowhere',
            f"EnvironmentFiles={file} (ignore_errors=no)",
            "EnvironmentFiles=/not/there (ignore_errors=yes)",
            "ExecStart={ path=/x }",
        )
        self.assertNotIn("SERVICES", taken)
        self.assertNotIn("PATH", taken)
        own = {name: taken[name] for name in "ABCDEF"}
        self.assertEqual(
            own,
            {"A": "1", "B": "two words", "C": "3", "D": "", "E": "5", "F": "six words"},
        )

    def test_with_settings_that_cannot_be_read_it_ends(self) -> None:
        # One that may be missing is as if it were not written.
        file = self.here / "not there"
        self.taken(f"EnvironmentFiles={file} (ignore_errors=yes)")
        said = io.StringIO()
        with contextlib.redirect_stderr(said), self.assertRaises(SystemExit):
            self.taken(f"EnvironmentFiles={file} (ignore_errors=no)")
        self.assertIn(f"this user may not read {file}", said.getvalue())

    def test_with_no_settings_of_airflow_it_ends_before_airflow_makes_them(
        self,
    ) -> None:
        (self.here / "airflow.cfg").unlink()
        said = io.StringIO()
        with contextlib.redirect_stderr(said), self.assertRaises(SystemExit) as ended:
            self.taken()
        self.assertEqual(ended.exception.code, 1)
        self.assertIn("there is no airflow.cfg in", said.getvalue())


class ALog(unittest.TestCase):
    RECORD = {
        "timestamp": "2026-01-02T03:04:05.678Z",
        "level": "error",
        "event": "Task failed",
        "error_detail": [
            {
                "exc_type": "RuntimeError",
                "exc_value": "no",
                "is_cause": False,
                "frames": [
                    {
                        "filename": "/v/site-packages/airflow/x.py",
                        "lineno": 1,
                        "name": "run",
                    },
                    {"filename": "/dags/a.py", "lineno": 7, "name": "load"},
                ],
            },
            {"exc_type": "ValueError", "exc_value": "why", "is_cause": True},
        ],
    }

    def test_an_error_is_told_with_its_cause_and_where_it_was(self) -> None:
        told = READS.told(self.RECORD).splitlines()
        self.assertEqual(
            told,
            [
                "03:04:05 ERROR Task failed",
                "  RuntimeError: no",
                "    /v/site-packages/airflow/x.py:1 run",
                "    /dags/a.py:7 load",
                "  because of ValueError: why",
            ],
        )
        short = READS.told(self.RECORD, short=True)
        self.assertNotIn("site-packages", short)
        self.assertIn("/dags/a.py:7 load", short)

    def test_what_is_not_an_error_goes_on_one_line(self) -> None:
        record = {"timestamp": "2026-01-02T03:04:05Z", "level": "info"}
        record |= {"event": "read 5 rows", "filename": "a.py", "lineno": 3}
        self.assertEqual(READS.told(record), "03:04:05 read 5 rows")
        record |= {"rejected": 0, "table": "a b"}
        self.assertEqual(
            READS.told(record), '03:04:05 read 5 rows rejected=0 table="a b"'
        )
        self.assertEqual(READS.told({"event": "x"}), "x")

    def test_what_a_task_gives_under_a_name_of_airflow_is_told(self) -> None:
        cases = (
            ({"logger": "own"}, 'logger="own"'),
            ({"logger": "tasks.load"}, 'logger="tasks.load"'),
            ({"logger": "airflow_own"}, 'logger="airflow_own"'),
            ({"logger": "task.stdout"}, ""),
            ({"filename": "sales.csv"}, 'filename="sales.csv"'),
            ({"sources": "two"}, 'sources="two"'),
            ({"error_detail": "no room"}, 'error_detail="no room"'),
            ({"error_detail": [1]}, "error_detail=[1]"),
            (
                {"error_detail": [{"exc_type": "X"}]},
                'error_detail=[{"exc_type": "X"}]',
            ),
            ({"ti": "one"}, 'ti="one"'),
            ({"logger": "task"}, ""),
            ({"logger": "airflow.x.Y"}, ""),
            ({"ti": "RuntimeTaskInstance(id=1)"}, ""),
        )
        for more, told in cases:
            with self.subTest(more):
                self.assertEqual(READS.told({"event": "x"} | more), f"x {told}".strip())

    def test_the_errors_inside_an_error_are_told(self) -> None:
        inside = {"exc_type": "ValueError", "exc_value": "one"}
        several = {"exc_type": "ExceptionGroup", "exc_value": "two of them"}
        several |= {"exc_notes": ["in the load"], "exceptions": [[inside], [inside]]}
        told = READS.told({"event": "x", "error_detail": [several]}).splitlines()
        self.assertEqual(
            told,
            [
                "x",
                "  ExceptionGroup: two of them",
                "  in the load",
                "    ValueError: one",
                "    ValueError: one",
            ],
        )

    def test_of_a_log_only_what_airflow_repeats_is_left_out(self) -> None:
        own = {"dag_id": "d", "run_id": "r", "task_id": "t", "map_index": -1}
        task = SimpleNamespace(**own, id="u")
        own |= {"try_number": 2, "ti_id": "u"}
        lines = [
            {"event": "::group::Log message source details", "sources": ["/a.log"]},
            {"event": "/b.log"},
            {"event": "::endgroup::"},
            {"event": "::group::Pre Execute", **own},
            {"event": "a ::group:: inside", **own, "dag_id": "another"},
            {"event": "::endgroup::", **own},
        ]
        reader = SimpleNamespace(read_log_stream=lambda *_: map(json.dumps, lines))
        module = ModuleType("airflow.utils.log.log_reader")
        module.TaskLogReader = lambda: reader
        with mock.patch.dict(sys.modules, {module.__name__: module}):
            said, sources = READS.records(task, 2)
        self.assertEqual(sources, ["/a.log", "/b.log"])
        self.assertEqual(
            said,
            [
                {"event": "::group::Pre Execute"},
                {"event": "a ::group:: inside", "dag_id": "another"},
                {"event": "::endgroup::"},
            ],
        )

    def test_how_long_it_took(self) -> None:
        ran = SimpleNamespace(start_date=AT, end_date=AT.replace(hour=5))
        self.assertIn("after 2:00:00", READS.took(ran))
        self.assertIn(
            "has not ended", READS.took(SimpleNamespace(start_date=AT, end_date=None))
        )
        self.assertEqual(
            READS.took(SimpleNamespace(start_date=None, end_date=None)), "never started"
        )


if __name__ == "__main__":
    unittest.main()
