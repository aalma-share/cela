"""The config: what a file has to say, and that no message quotes one."""

import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

from base import config, config_edit
from base.config import ConfigError
from base.folders import Folders
from base.systems import systems
from tests.machine import CLOUD, WEB_CHECK


class AppToml(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folders = Folders(Path(tmp.name).resolve() / "cela")
        self.folders.config.mkdir(parents=True)

    def write(self, text: str) -> None:
        self.folders.app_file.write_text(text, encoding="utf-8")

    def test_the_client_is_read_and_may_not_be_there(self) -> None:
        self.assertIsNone(config.read_app(self.folders))
        for text, client in (
            ("", None),
            ('client = "Company A"\n', "Company A"),
            # What a version of before left there.
            ('client = "Company A"\n[channel]\naddress = "x"\n', "Company A"),
        ):
            self.write(text)
            with self.subTest(text):
                self.assertEqual(config.read_app(self.folders), client)
        self.folders.app_file.write_bytes(b'\xef\xbb\xbfclient = "A"')
        self.assertEqual(config.read_app(self.folders), "A")

    def test_a_client_that_is_not_a_name_is_refused(self) -> None:
        for text in ("client = 5\n", 'client = "a\\nb"\n'):
            self.write(text)
            with self.subTest(text), self.assertRaises(ConfigError):
                config.read_app(self.folders)

    def test_what_is_not_toml_is_told_by_its_place_alone(self) -> None:
        self.write('client = "ok"\npassword = secret-text\n')
        with self.assertRaisesRegex(ConfigError, "mistake at line 2") as caught:
            config.read_app(self.folders)
        self.assertNotIn("secret-text", str(caught.exception))


class TheConnections(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folders = Folders(Path(tmp.name).resolve() / "cela")
        self.folders.connections.mkdir(parents=True)

    def write(self, text: str, kind: str = "host") -> None:
        path = config.connections_file(self.folders, kind)
        path.write_text(text, encoding="utf-8")

    def mistake(self, text: str) -> str:
        self.write(text)
        found = config.read_connections(self.folders)
        self.assertEqual(found.found, {})
        return found.mistakes["host.toml"]

    def test_a_connection_reads_as_it_was_written(self) -> None:
        self.write(WEB_CHECK)
        found = config.read_connections(self.folders)
        self.assertEqual(found.mistakes, {})
        self.assertEqual(
            found.found["web-check"],
            config.Connection(
                name="web-check",
                type="host",
                environment=None,
                about="Where the drivers come from",
                allow=(),
                paused=False,
                settings={"hosts": ["pypi.org", "*.example.com"]},
            ),
        )

    def test_with_no_file_or_an_empty_one_there_is_none(self) -> None:
        nothing = config.Connections({}, {})
        self.assertEqual(config.read_connections(self.folders), nothing)
        self.write("# nothing yet\n")
        self.assertEqual(config.read_connections(self.folders), nothing)

    def test_each_mistake_refuses_the_file_and_says_where_it_is(self) -> None:
        hosts = 'hosts = ["pypi.org"]\n'
        for text, said in (
            ("[[connection]]\n" + hosts, "connection 1: name is needed"),
            (f'[[connection]]\nname = "a b"\n{hosts}', "name is needed"),
            ('[[connection]]\nname = "a"\n', "hosts is needed"),
            ('[[connection]]\nname = "a"\nhosts = []\n', "hosts is needed"),
            ('[[connection]]\nname = "a"\nhosts = "pypi.org"\n', "hosts is needed"),
            ('[[connection]]\nname = "a"\nhosts = [5]\n', "hosts is needed"),
            (
                '[[connection]]\nname = "a"\nhosts = ["https://x.org"]\n',
                "is not a host",
            ),
            (f'[[connection]]\nname = "a"\nserver = "x"\n{hosts}', "server is not"),
            (f'[[connection]]\nname = "a"\nenvironment = "dev"\n{hosts}', "environ"),
            (f'[[connection]]\nname = "a"\nallow = ["UPDATE"]\n{hosts}', "does not"),
            (f'[[connection]]\nname = "a"\nallow = "x"\n{hosts}', "does not offer"),
            (f'[[connection]]\nname = "a"\npaused = "no"\n{hosts}', "true or false"),
            (f'[[connection]]\nname = "a"\nabout = "a\\nb"\n{hosts}', "one line"),
            (WEB_CHECK + WEB_CHECK, "web-check is there twice"),
            (WEB_CHECK + WEB_CHECK.replace("web", "Web"), "is there twice"),
            (WEB_CHECK + f'[[connection]]\nname = "b c"\n{hosts}', "connection 2:"),
            (WEB_CHECK + "[other]\n", "only"),
            ("connection = 5\n", "only"),
            ("connection = [5]\n", "connection 1: it is not"),
            ("[[connection]\n", "host.toml has a mistake at line 1"),
        ):
            with self.subTest(text):
                self.assertIn(said, self.mistake(text))

    def test_what_may_be_left_out_is_nothing_and_not_a_mistake(self) -> None:
        self.write(CLOUD, "azure")
        tenant = "33333333-3333-3333-3333-333333333333"
        for text, wanted in (
            ("", None),
            ('tenant = ""\n', None),
            (f'tenant = "{tenant}"\n', tenant),
        ):
            self.write(CLOUD + text, "azure")
            found = config.read_connections(self.folders).found["cloud-dev"]
            self.assertEqual(found.settings["tenant"], wanted)
            self.assertEqual(found.environment, "dev")
        self.write(CLOUD + "tenant = 5\n", "azure")
        mistakes = config.read_connections(self.folders).mistakes
        self.assertIn("tenant is needed", mistakes["azure.toml"])

    def test_a_file_with_a_mistake_loses_only_its_own_connections(self) -> None:
        self.write(WEB_CHECK)
        self.write("x", "azure")
        found = config.read_connections(self.folders)
        self.assertEqual(list(found.found), ["web-check"])
        self.assertEqual(list(found.mistakes), ["azure.toml"])

    def test_the_purpose_that_a_version_before_wrote_is_no_mistake(self) -> None:
        self.write(WEB_CHECK + 'purpose = "work"\n')
        found = config.read_connections(self.folders)
        self.assertEqual((list(found.found), found.mistakes), (["web-check"], {}))
        written = config_edit.written(found.found["web-check"])
        self.assertNotIn("purpose", written)

    def test_a_type_that_only_a_version_before_had_is_passed_over(self) -> None:
        self.write(WEB_CHECK)
        for gone in ("repositories", "network"):
            self.write('[[connection]]\nname = "app"\n', gone)
        found = config.read_connections(self.folders)
        self.assertEqual((list(found.found), found.mistakes), (["web-check"], {}))

    def test_a_name_in_two_files_is_a_mistake_of_both(self) -> None:
        one, two = systems()["host"], "other"
        types = {"host": one, two: replace(one, id="host")}
        self.write(WEB_CHECK)
        self.write(WEB_CHECK.replace("web-check", "Web-Check"), two)
        with mock.patch.object(config, "systems", return_value=types):
            found = config.read_connections(self.folders)
        self.assertEqual(found.found, {})
        self.assertEqual(set(found.mistakes), {"host.toml", "other.toml"})
        for said in found.mistakes.values():
            self.assertIn("host.toml and in other.toml", said)


if __name__ == "__main__":
    unittest.main()
