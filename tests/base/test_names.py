"""The names that every type reads the same way."""

import unittest

from base.names import AGENTS, connection_name, secret_file


class ASecretFile(unittest.TestCase):
    def test_it_is_known_by_its_name(self) -> None:
        for path in (
            ".env",
            "/.ENV",
            "/app/.env.local",
            "/app/.env/",
            "/a/b/cert.Pem",
            "a\\b\\cert.pfx",
            "/a/x.key. .",
            "/keys.key/readme.md",
            "/prod.env",
            "/server.key.bak",
            "/infra/x.tfstate",
        ):
            with self.subTest(path):
                self.assertTrue(secret_file(path))

    def test_the_rest_are_not(self) -> None:
        for path in ("", "/", "/app/env", "/a.envx", "/key", "/x.keys", "/pem/a.py"):
            with self.subTest(path):
                self.assertIsNone(secret_file(path))


class AnAgent(unittest.TestCase):
    def test_it_is_found_among_words(self) -> None:
        self.assertTrue(AGENTS.search("made by Claude"))
        self.assertTrue(AGENTS.search("gpt-5"))
        self.assertTrue(AGENTS.search("Task 1 gpt 5"))
        self.assertFalse(AGENTS.search("a GPT of one disk"))
        self.assertFalse(AGENTS.search("claudette and the geminids"))


class AConnection(unittest.TestCase):
    def test_its_name_is_made_from_what_was_found(self) -> None:
        self.assertEqual(connection_name("Sub Data (PRE)"), "sub-data-pre")
        self.assertEqual(connection_name("2-app dev_"), "app-dev")
