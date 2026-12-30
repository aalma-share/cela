"""What is over 30 days old goes to the history, whole, and nothing is lost."""

import os
import sys
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest import mock

from base import files
from base.folders import Folders
from base.history import delete_old_images, move_what_is_old

NOW = datetime(2026, 12, 16, 12, tzinfo=UTC)


class DeletingOldImages(unittest.TestCase):
    def test_only_the_ones_of_requests_of_over_a_day_ago_go(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            here = Folders(Path(tmp) / "cela")
            delete_old_images(here, NOW)
            old, new = "r-20261215T115959-0000000a", "r-20261215T120001-0000000b"
            for name in (old, new, "holidays"):
                (here.images / name).mkdir(parents=True)
                (here.images / name / "1.png").write_bytes(b"1")
            delete_old_images(here, NOW)
            left = {path.name for path in here.images.iterdir()}
            self.assertEqual(left, {new, "holidays"})


class MovingWhatIsOld(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folders = Folders(Path(tmp.name) / "cela")
        for day in ("2026-10-31", "2026-11-15", "2026-11-16", "2026-12-16"):
            self.write(f"activity/{day}.jsonl", day)
            self.write(f"answers/{day}/r-1.json", day)
        self.write("activity/2026-11-15.page.jsonl", "a test")

    def write(self, name: str, text: str) -> None:
        path = self.folders.logs / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def there(self) -> dict[str, str]:
        return {
            path.relative_to(self.folders.logs).as_posix(): path.read_text()
            for path in self.folders.logs.rglob("*")
            if path.is_file()
        }

    def test_each_old_day_goes_to_its_month_and_the_rest_stays(self) -> None:
        before = self.there()
        move_what_is_old(self.folders, NOW)
        now = self.there()
        self.assertEqual(sorted(now.values()), sorted(before.values()))
        self.assertEqual(
            {name for name in now if name.startswith("history")},
            {
                "history/2026-10/activity/2026-10-31.jsonl",
                "history/2026-10/answers/2026-10-31/r-1.json",
                "history/2026-11/activity/2026-11-15.jsonl",
                "history/2026-11/activity/2026-11-15.page.jsonl",
                "history/2026-11/answers/2026-11-15/r-1.json",
            },
        )
        move_what_is_old(self.folders, NOW)
        self.assertEqual(self.there(), now)

    def test_nothing_is_put_over_what_is_in_its_place(self) -> None:
        self.write("history/2026-11/activity/2026-11-15.jsonl", "another")
        self.write("history/2026-11/answers/2026-11-15/r-2.json", "another")
        before = self.there()
        move_what_is_old(self.folders, NOW)
        now = self.there()
        self.assertEqual(sorted(now.values()), sorted(before.values()))
        for name in ("activity/2026-11-15.jsonl", "answers/2026-11-15/r-1.json"):
            self.assertEqual(now[name], "2026-11-15")

    def test_one_that_is_open_stays_for_another_time_and_the_rest_goes(self) -> None:
        real = os.rename

        def rename(path: Path, to: Path) -> None:
            if path.name == "2026-10-31.jsonl":
                raise PermissionError("in use")
            real(path, to)

        with mock.patch.object(files.os, "rename", rename):
            move_what_is_old(self.folders, NOW)
        self.assertIn("activity/2026-10-31.jsonl", self.there())
        self.assertIn("history/2026-11/activity/2026-11-15.jsonl", self.there())
        move_what_is_old(self.folders, NOW)
        self.assertNotIn("activity/2026-10-31.jsonl", self.there())

    def test_what_is_not_a_day_stays(self) -> None:
        self.write("activity/notes.txt", "mine")
        self.write("activity/2026-10-31.jsonl.bak", "mine")
        move_what_is_old(self.folders, NOW)
        self.assertIn("activity/notes.txt", self.there())
        self.assertIn("activity/2026-10-31.jsonl.bak", self.there())

    def test_with_no_logs_there_is_nothing_to_do(self) -> None:
        empty = Folders(self.folders.root / "other")
        move_what_is_old(empty, NOW)
        self.assertFalse(empty.root.exists())

    @unittest.skipIf(sys.platform == "win32", "Windows has no file modes")
    def test_the_history_is_for_the_owners_account_only(self) -> None:
        move_what_is_old(self.folders, NOW)
        self.assertEqual(self.folders.history.stat().st_mode & 0o777, 0o700)


if __name__ == "__main__":
    unittest.main()
