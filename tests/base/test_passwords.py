"""A password goes to Windows Credential Manager and comes back, and to nowhere else."""

import ctypes
import sys
import unittest
from ctypes import wintypes

from base import passwords
from base.passwords import PasswordError
from base.request import new_id
from tests.machine import now


@unittest.skipUnless(sys.platform == "win32", "only Windows keeps them")
class OnWindows(unittest.TestCase):
    def setUp(self) -> None:
        self.of = f"try/{new_id(now())}/Reader"
        self.addCleanup(self.forget)

    def forget(self) -> None:
        library = ctypes.WinDLL("advapi32")
        library.CredDeleteW.argtypes = [wintypes.LPCWSTR, *[wintypes.DWORD] * 2]
        library.CredDeleteW(f"cela:{self.of.lower()}", 1, 0)

    def test_what_is_kept_comes_back_whole(self) -> None:
        self.assertIsNone(passwords.kept(self.of))
        for password in ("x", 'x é; {y} = "z" \'', "€" * 256, "😀" * 10):
            with self.subTest(len(password)):
                passwords.keep(self.of, "Reader", password)
                self.assertEqual(passwords.kept(self.of), password)
        self.assertEqual(passwords.kept(self.of.upper()), password)

    def test_one_that_does_not_fit_is_refused_and_not_said(self) -> None:
        with self.assertRaises(PasswordError) as caught:
            passwords.keep(self.of, "Reader", "secret" * 500)
        self.assertNotIn("secret", str(caught.exception))
        self.assertIsNone(passwords.kept(self.of))


@unittest.skipIf(sys.platform == "win32", "Windows keeps them")
class Elsewhere(unittest.TestCase):
    def test_nothing_else_keeps_them(self) -> None:
        for does in (
            lambda: passwords.kept("try"),
            lambda: passwords.keep("try", "x", "y"),
        ):
            with self.assertRaisesRegex(PasswordError, "only Windows"):
                does()


if __name__ == "__main__":
    unittest.main()
