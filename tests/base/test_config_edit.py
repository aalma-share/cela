"""Changing one connection: only it changes, only if nobody did before, and kept."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from base import config, config_edit
from base.config import ConfigError
from base.files import ChangedError
from base.folders import Folders

BY_HAND = """# Mine: do not touch
[[connection]]
name = "one"   # the first
hosts = [
  "a.example.com",
]

# About the second
[[ connection ]] # spaced
hosts = ["b.example.com"]
name = "two"
about = "Kept"

# About the third
[[connection]]
name = "three"
hosts = ["c.example.com"]
# The end
"""


class Changing(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folders = Folders(Path(tmp.name).resolve() / "cela")
        self.path = config.connections_file(self.folders, "network")

    def write(self, text: str, newline: str = "\n") -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_bytes(text.replace("\n", newline).encode("utf-8"))

    def text(self) -> str:
        return self.path.read_bytes().decode("utf-8")

    def kept(self) -> list[bytes]:
        return [path.read_bytes() for path in sorted(self.folders.before.glob("*/*"))]

    def save(
        self, name: str | None, value: dict, mark: str | None = None
    ) -> config.Connection:
        if mark is None:
            mark = config_edit.see(self.folders, "network").mark()
        return config_edit.save(self.folders, "network", name, value, mark)

    def test_the_first_connection_makes_the_file(self) -> None:
        made = self.save(None, {"name": "web", "hosts": ["pypi.org"]})
        self.assertEqual(made.name, "web")
        wanted = '[[connection]]\nname = "web"\nhosts = ["pypi.org"]\n'
        self.assertEqual(self.text(), wanted)
        self.assertEqual(self.kept(), [])

    def test_a_new_one_goes_at_the_end_and_nothing_else_moves(self) -> None:
        self.write(BY_HAND)
        self.save(None, {"name": "four", "hosts": ["d.example.com"]})
        added = '\n[[connection]]\nname = "four"\nhosts = ["d.example.com"]\n'
        self.assertEqual(self.text(), BY_HAND + added)
        self.assertEqual(self.kept(), [BY_HAND.encode()])

    def test_a_change_touches_its_own_lines_alone(self) -> None:
        value = {"name": "two", "about": 'Say "hi" \\ é', "hosts": ["z.example.com"]}
        new = (
            '[[connection]]\nname = "two"\nabout = "Say \\"hi\\" \\\\ é"\n'
            'hosts = ["z.example.com"]\n'
        )
        first = BY_HAND.index("[[ connection ]]")
        last = BY_HAND.index("\n# About the third")
        for newline in ("\n", "\r\n"):
            with self.subTest(newline):
                self.write(BY_HAND, newline)
                self.save("two", value)
                wanted = BY_HAND[:first] + new + BY_HAND[last:]
                self.assertEqual(self.text(), wanted.replace("\n", newline))
                found = config.read_connections(self.folders).found
                self.assertEqual(list(found), ["one", "two", "three"])
                self.assertEqual(found["two"].about, value["about"])

    def test_one_changed_since_it_was_read_is_left_as_it_is(self) -> None:
        self.write(BY_HAND)
        mark = config_edit.see(self.folders, "network").mark()
        self.write(BY_HAND + "# more\n")
        with self.assertRaises(ChangedError):
            self.save("two", {"name": "two", "hosts": ["z.example.com"]}, mark)
        self.assertEqual(self.text(), BY_HAND + "# more\n")
        self.path.unlink()
        with self.assertRaises(ChangedError):
            self.save(None, {"name": "two", "hosts": ["z.example.com"]}, mark)
        self.assertFalse(self.path.exists())
        self.assertEqual(self.kept(), [])

    def test_one_changed_while_it_is_saved_is_left_as_it_is_too(self) -> None:
        self.write(BY_HAND)
        real = config_edit.files.write_new

        def then_change(*args: object) -> None:
            real(*args)
            self.write("# by hand, meanwhile\n")

        with (
            mock.patch.object(config_edit.files, "write_new", then_change),
            self.assertRaises(ChangedError),
        ):
            self.save("two", {"name": "two", "hosts": ["z.example.com"]})
        self.assertEqual(self.text(), "# by hand, meanwhile\n")

    def test_what_would_be_a_mistake_is_not_written(self) -> None:
        self.write(BY_HAND)
        for name, value in (
            ("two", {"name": "three", "hosts": ["z.example.com"]}),
            ("two", {"name": "THREE", "hosts": ["z.example.com"]}),
            (None, {"name": "one", "hosts": ["z.example.com"]}),
            (None, {"name": "new", "hosts": ["https://x.org"]}),
            (None, {"name": "new", "hosts": []}),
            (None, {"name": "new", "hosts": ["z.example.com"], "server": "x"}),
            (None, {"name": 'x"\nallow = ["UPDATE"]', "hosts": ["z.example.com"]}),
            ("gone", {"name": "gone", "hosts": ["z.example.com"]}),
        ):
            with self.subTest(value), self.assertRaises(ConfigError):
                self.save(name, value)
        self.assertEqual(self.text(), BY_HAND)
        self.assertEqual(self.kept(), [])

    def test_a_file_with_a_mistake_is_not_changed(self) -> None:
        self.write(BY_HAND + "[[connection]]\n")
        with self.assertRaises(ConfigError):
            self.save("two", {"name": "two", "hosts": ["z.example.com"]})
        self.assertEqual(self.text(), BY_HAND + "[[connection]]\n")

    def test_one_written_in_a_way_it_cannot_follow_is_left_to_the_owner(self) -> None:
        for text in (
            'connection = [{name = "two", hosts = ["b.example.com"]}]\n',
            '[[connection]]\nname = "one"\nhosts = ["a.example.com"]\n'
            '[["connection"]]\nname = "two"\nhosts = ["b.example.com"]\n',
        ):
            self.write(text)
            with (
                self.subTest(text),
                self.assertRaisesRegex(ConfigError, "only you can change"),
            ):
                self.save("two", {"name": "two", "hosts": ["z.example.com"]})
            self.assertEqual(self.text(), text)

    def test_what_is_shown_is_what_is_written(self) -> None:
        self.write(BY_HAND)
        two = config.read_connections(self.folders).found["two"]
        value = config_edit.written(two)
        self.assertEqual(
            value, {"name": "two", "about": "Kept", "hosts": ["b.example.com"]}
        )
        self.save("two", value | {"paused": True})
        self.assertIn(
            config_edit.connection_text(value | {"paused": True}), self.text()
        )
        self.assertTrue(config.read_connections(self.folders).found["two"].paused)


if __name__ == "__main__":
    unittest.main()
