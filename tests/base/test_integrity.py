"""That a file of an install which is not as it was published is found, and when."""

import shutil
import sys
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest import mock

from base import integrity
from base.integrity import ChangedInstallError
from tests.machine import Machine


class TheFilesOfAnInstall(Machine):
    def setUp(self) -> None:
        super().setUp()
        self.own = self.install()

    def is_well(self, now: bool = True) -> bool:
        try:
            integrity.look(self.here, now)
        except ChangedInstallError:
            return False
        return True

    def later(self, **time: int) -> object:
        """Has the clock say another time."""
        clock = mock.Mock(wraps=datetime)
        clock.now.return_value = datetime.now(UTC) + timedelta(**time)
        return mock.patch.object(integrity, "datetime", clock)

    def test_one_that_was_edited_added_or_lost_is_found(self) -> None:
        self.assertTrue(self.is_well())
        check = self.own / "systems" / "check.py"
        for change, back in (
            (lambda: check.write_text("as Published"), None),
            (check.unlink, None),
            (lambda: check.rename(check.with_name("x.py")), check.with_name("x.py")),
            ((self.own / "systems" / "x.toml").touch, self.own / "systems" / "x.toml"),
            ((self.own / "json.py").touch, self.own / "json.py"),
        ):
            change()
            self.assertFalse(self.is_well())
            if back:
                back.unlink()
            check.write_text("as published")
            self.assertTrue(self.is_well())

    def test_what_an_install_and_python_leave_there_does_not_count(self) -> None:
        for name in (".venv/pyvenv.cfg", "installed", "systems/__pycache__/x.pyc"):
            (self.own / name).parent.mkdir(exist_ok=True)
            (self.own / name).touch()
        self.assertTrue(self.is_well())
        # Only there: anywhere else it would hide one that was added.
        (self.own / "systems" / "installed").touch()
        self.assertFalse(self.is_well())

    @unittest.skipIf(sys.platform == "win32", "there a link takes an administrator")
    def test_a_folder_added_by_a_link_is_found(self) -> None:
        (self.tmp / "other").mkdir()
        (self.own / "systems" / "other").symlink_to(self.tmp / "other")
        self.assertFalse(self.is_well())

    def test_when_it_was_last_well_goes_though_somebody_reads_it(self) -> None:
        self.assertTrue(self.is_well())
        (self.own / "README.md").write_text("edited")
        real, tries = Path.unlink, []

        def unlink(path: Path, **how: bool) -> None:
            tries.append(path)
            if len(tries) < 3:
                raise PermissionError(13, "it is held")
            real(path, **how)

        with (
            mock.patch.object(Path, "unlink", unlink),
            mock.patch("base.files.sys.platform", "win32"),
        ):
            self.assertFalse(self.is_well())
        self.assertFalse(self.is_well(now=False))

    def test_with_nothing_that_says_how_they_were_it_is_not_well(self) -> None:
        for said in ("", "[]", "{}"):
            (self.own / "published").write_text(said)
            with self.subTest(said):
                self.assertFalse(self.is_well())
        (self.own / "published").unlink()
        self.assertFalse(self.is_well())

    def test_it_looks_once_an_hour_and_when_it_is_told(self) -> None:
        first = integrity.look(self.here)
        with mock.patch.object(integrity, "_of_all") as looked:
            with self.later(minutes=59):
                self.assertEqual(integrity.look(self.here), first)
            looked.assert_not_called()
        (self.own / "README.md").write_text("edited")
        self.assertTrue(self.is_well(now=False))
        with self.later(minutes=61):
            self.assertFalse(self.is_well(now=False))

    def test_a_clock_that_went_back_does_not_put_it_off(self) -> None:
        with self.later(days=300):
            integrity.look(self.here)
        (self.own / "README.md").write_text("edited")
        self.assertFalse(self.is_well(now=False))

    def test_once_it_is_not_well_each_look_is_a_new_one_until_it_is(self) -> None:
        self.assertTrue(self.is_well())
        (self.own / "README.md").write_text("edited")
        self.assertFalse(self.is_well())
        self.assertFalse(self.is_well(now=False))
        (self.own / "README.md").write_text("as published")
        self.assertTrue(self.is_well(now=False))

    def test_what_is_kept_of_the_last_time_is_of_these_files_only(self) -> None:
        self.assertTrue(self.is_well())
        said = (self.own / "published").read_text()
        (self.own / "published").write_text(said.replace('"files": "', '"files": "0'))
        self.assertFalse(self.is_well(now=False))
        for kept in ("", "x", "a b c", "\xff"):
            self.here.looked.write_text(kept, encoding="latin-1")
            with self.subTest(kept):
                self.assertFalse(self.is_well(now=False))

    def test_one_that_cannot_be_kept_looks_again_and_goes_on(self) -> None:
        with mock.patch.object(integrity.files, "write_again", side_effect=OSError):
            self.assertTrue(self.is_well())
        self.assertFalse(self.here.looked.exists())

    def test_one_that_cannot_be_read_is_told(self) -> None:
        with (
            mock.patch.object(integrity, "_of_all", side_effect=OSError(13, "held")),
            self.assertRaisesRegex(ChangedInstallError, "cannot all be read .held"),
        ):
            integrity.look(self.here)

    def test_no_file_of_it_says_whether_it_is_looked_at(self) -> None:
        # As when the number that the code says of itself is edited.
        other = self.own.rename(self.own.with_name("0.0.9"))
        with mock.patch.object(integrity.folders, "PROGRAM", other):
            self.assertTrue(self.is_well())
            (other / "README.md").write_text("edited")
            self.assertFalse(self.is_well())

    def test_the_repository_is_not_an_install(self) -> None:
        elsewhere = self.tmp / "repos" / self.own.name
        shutil.copytree(self.own, elsewhere)
        with mock.patch.object(integrity.folders, "PROGRAM", elsewhere):
            self.assertIsNone(integrity.look(self.here, now=True))


if __name__ == "__main__":
    unittest.main()
