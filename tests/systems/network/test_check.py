"""Network check asks only the hosts on its list, by a name and a path alone."""

import unittest

from base.errors import RefusedError
from systems.network import check

SETTINGS = {"hosts": ["pypi.org", "*.Example.com"]}


def asked(*args: str) -> dict:
    return {"args": list(args), "file": None}


class WhatIsAsked(unittest.TestCase):
    def test_a_host_on_the_list_may_be_asked(self) -> None:
        for args, wanted in (
            (["pypi.org"], ("pypi.org", "/")),
            (["PyPI.org.", "/simple/ruff/"], ("pypi.org", "/simple/ruff/")),
            (["a.example.com"], ("a.example.com", "/")),
            (["a.b.example.com", "/health"], ("a.b.example.com", "/health")),
        ):
            with self.subTest(args):
                self.assertEqual(check.check(asked(*args), SETTINGS), "read")
                self.assertEqual(check.target(asked(*args), SETTINGS), wanted)

    def test_anything_else_is_refused(self) -> None:
        for args in (
            [],
            ["example.com"],
            ["evil-example.com"],
            ["a.example.com.evil.test"],
            ["files.pypi.org"],
            ["pypi.org:8443"],
            ["https://pypi.org"],
            ["user@pypi.org"],
            ["pypi.org/simple"],
            ["10.0.0.1"],
            ["127.0.0.1"],
            ["localhost"],
            ["[::1]"],
            ["pypi.org\n"],
            ["pypi.org", "simple"],
            ["pypi.org", "/x?token=1"],
            ["pypi.org", "/x#y"],
            ["pypi.org", "/a b"],
            ["pypi.org", "/a\r\nHost: evil.test"],
            ["pypi.org", "/a", "/b"],
            ["pypi.org", "/" + "a" * 201],
        ):
            with self.subTest(args), self.assertRaises(RefusedError):
                check.check(asked(*args), SETTINGS)

    def test_a_refusal_names_the_hosts_that_may_be_asked(self) -> None:
        with self.assertRaisesRegex(RefusedError, r"may ask pypi\.org, \*\.Example"):
            check.check(asked("example.net"), SETTINGS)


class TheList(unittest.TestCase):
    def test_only_names_of_hosts_and_of_what_is_under_one(self) -> None:
        check.check_settings(SETTINGS)
        for host in (
            "https://pypi.org",
            "pypi.org:443",
            "*",
            "*.com",
            "com",
            "*.*.example.com",
            "a.*.com",
            "10.0.0.1",
            "*.0.0.1",
            "pypi.org/simple",
            "",
            " pypi.org",
            "-a.example.com",
        ):
            with self.subTest(host), self.assertRaises(ValueError):
                check.check_settings({"hosts": ["pypi.org", host]})


if __name__ == "__main__":
    unittest.main()
