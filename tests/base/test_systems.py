"""Each type's catalogue, what the page shows, agrees with the code that decides."""

import importlib
import inspect
import sys
import unittest
from unittest import mock

from base.systems import systems
from tests.systems.db2 import stand_in_driver as ibm_db
from tests.systems.ibmi import stand_in_driver as jpype
from tests.systems.mongodb import stand_in_driver as pymongo
from tests.systems.oracle import stand_in_driver as oracledb
from tests.systems.postgresql import stand_in_driver as psycopg
from tests.systems.sqlserver import stand_in_driver as mssql_python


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
            list(systems()),
            [
                *("azure", "azuresql", "db2", "devops", "ibmi", "jira", "linux"),
                *("mongodb", "network", "oracle", "postgresql", "sqlserver"),
            ],
        )
        for kind, system in systems().items():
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
        for kind, system in systems().items():
            settings = {
                field.key: None
                if field.optional
                else field.example.split(", ")
                if field.list
                else field.example
                for field in system.fields
            }
            with self.subTest(kind):
                system.check().check_settings(settings)

    def test_the_example_of_each_field_passes_its_own_check(self) -> None:
        for kind, system in systems().items():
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


class NetworkCheck(unittest.TestCase):
    def test_it_offers_no_exception_and_only_ever_reads(self) -> None:
        network = systems()["network"]
        self.assertEqual(network.exceptions, {})
        self.assertFalse(network.environment)
        asked = {"args": ["pypi.org"], "file": None}
        verdict = network.check().check(asked, {"hosts": ["pypi.org"]})
        self.assertEqual(verdict, "read")


if __name__ == "__main__":
    unittest.main()
