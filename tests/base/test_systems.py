"""Each type's catalogue, what the page shows, agrees with the code that decides."""

import importlib
import inspect
import json
import shlex
import sys
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

import tests
from base.errors import RefusedError
from base.systems import System, systems
from tests.systems.db2 import stand_in_driver as ibm_db
from tests.systems.ibmi import stand_in_driver as jpype
from tests.systems.mongodb import stand_in_driver as pymongo
from tests.systems.oracle import stand_in_driver as oracledb
from tests.systems.postgresql import stand_in_driver as psycopg
from tests.systems.sqlserver import stand_in_driver as mssql_python

# Without the type that only the tests have.
REAL = {kind: system for kind, system in systems().items() if kind != "host"}
# For each thing that the page says a type never does: what is asked, and a part of why
# it is refused. Where no request shows it, the name of the test that does.
NEVER = json.loads(
    Path(tests.__file__).with_name("systems").joinpath("never.json").read_text("utf-8")
)


def settings_of(system: System) -> dict[str, Any]:
    """Returns the settings of a type's own examples, without what may be left out."""
    return {
        field.key: None
        if field.optional
        else field.example.split(", ")
        if field.list
        else field.example
        for field in system.fields
    }


class EveryType(unittest.TestCase):
    def setUp(self) -> None:
        # Only the Python of each driver has it.
        there = {"mssql_python": mssql_python, "ibm_db": ibm_db, "oracledb": oracledb}
        there |= {"psycopg": psycopg, "psycopg.adapt": psycopg.adapt}
        there |= {"psycopg.conninfo": psycopg.conninfo}
        there |= {"jpype": jpype} | pymongo.MODULES
        self.enterContext(mock.patch.dict(sys.modules, there))

    def test_its_folder_has_what_the_command_and_the_page_ask_for(self) -> None:
        self.assertEqual(
            list(REAL),
            [
                *("azure", "azuresql", "db2", "devops", "ibmi", "jira", "linux"),
                *("mongodb", "oracle", "postgresql", "runbook", "sqlserver"),
            ],
        )
        for kind, system in REAL.items():
            with self.subTest(kind):
                run = importlib.import_module(f"systems.{kind}.run")
                self.assertEqual(
                    list(inspect.signature(system.check().check).parameters),
                    ["request", "settings"],
                )
                self.assertEqual(
                    list(inspect.signature(run.run).parameters),
                    ["request", "settings", "verdict"],
                )
                self.assertEqual(
                    list(inspect.signature(run.test).parameters), ["settings"]
                )
                self.assertEqual(bool(system.finds), hasattr(run, "find"))
                # Only a type reached by commands has something to add to them.
                self.assertTrue(system.commands or not system.adds)
                self.assertTrue(system.icon().is_file())
                self.assertTrue(system.reads and system.never and system.fields)
                self.assertNotIn("<script", system.icon().read_text(encoding="utf-8"))

    def test_what_may_be_left_out_may_be_so_for_its_own_check(self) -> None:
        for kind, system in REAL.items():
            with self.subTest(kind):
                system.check().check_settings(settings_of(system))

    def test_the_example_of_each_field_passes_its_own_check(self) -> None:
        for kind, system in REAL.items():
            settings = {
                field.key: field.choices[0]
                if field.choices
                else field.example.split(", ")
                if field.list
                else field.example
                for field in system.fields
            }
            with self.subTest(kind):
                system.check().check_settings(settings)


class WhatItNeverDoes(unittest.TestCase):
    """What the page says that a type never does is what its check refuses."""

    def test_each_line_of_the_page_has_what_shows_it(self) -> None:
        self.assertEqual(
            {kind: list(system.never) for kind, system in REAL.items()},
            {kind: list(lines) for kind, lines in NEVER.items()},
        )
        for kind, lines in NEVER.items():
            for line, shown in lines.items():
                with self.subTest(kind, line=line):
                    self.assertTrue(shown)

    def test_what_shows_it_is_refused_for_that_reason(self) -> None:
        for kind, lines in NEVER.items():
            system = REAL[kind]
            for line, shown in lines.items():
                for one in shown:
                    with self.subTest(kind, line=line, shown=one):
                        self._shows(system, one)

    def _shows(self, system: System, one: str | list[str]) -> None:
        if isinstance(one, str):
            self.assertTrue(callable(_named(one)))
            return
        text, why = one
        # As its type is asked: words of a command, one text, or what a file has.
        asked = {"words": shlex.split(text), "one": [text], "text": []}[system.file]
        request = {"args": asked, "file": None if asked else text}
        with self.assertRaises(RefusedError) as caught:
            system.check().check(request, settings_of(system))
        self.assertIn(why, str(caught.exception))


def _named(test: str) -> Any:
    module, group, name = test.rsplit(".", 2)
    return getattr(getattr(importlib.import_module(module), group), name)


if __name__ == "__main__":
    unittest.main()
