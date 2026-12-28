"""The activity: one whole line per step, read back as one record per request."""

import stat
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

from base import activity
from base.activity import Activity, ActivityError
from base.activity_reader import find_record
from base.folders import Folders

ID = "r-20261217T100005-7f3a9c1e"
OTHER = "r-20261218T000001-00000001"


class TheActivity(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folders = Folders(Path(tmp.name) / "cela")
        self.activity = Activity(self.folders)
        self.file = self.folders.activity / "2026-12-17.jsonl"

    def test_each_line_goes_to_the_file_of_the_day_its_request_was_asked(self) -> None:
        self.activity.write("received", ID, channel="x", why=None)
        self.activity.write("received", OTHER)
        self.activity.write("ended", ID, outcome="done", text="one\ntwo é")
        names = sorted(path.name for path in self.folders.activity.iterdir())
        self.assertEqual(names, ["2026-12-17.jsonl", "2026-12-18.jsonl"])
        self.assertEqual(self.file.read_bytes().count(b"\n"), 2)
        found, ending = find_record(self.folders, ID)
        self.assertEqual(ending, activity.AGENT)
        steps = [line["step"] for line in found.lines]
        self.assertEqual(steps, ["received", "ended"])
        self.assertEqual(found.line("ended")["text"], "one\ntwo é")
        self.assertNotIn("why", found.line("received"))
        self.assertIsNone(found.line("started"))

    def test_a_line_cut_by_a_crash_is_left_out_and_the_next_one_is_whole(self) -> None:
        self.activity.write("received", ID)
        with open(self.file, "ab") as handle:
            handle.write(b'{"at": "2026-12-17", "id": "r-')
        self.activity.write("ended", ID, outcome="done")
        steps = [line["step"] for line in find_record(self.folders, ID)[0].lines]
        self.assertEqual(steps, ["received", "ended"])

    def test_what_is_not_a_step_or_has_no_id_is_refused(self) -> None:
        for step, request_id in (("thought", ID), ("received", "../x")):
            with self.subTest(step), self.assertRaises(ActivityError):
                self.activity.write(step, request_id)

    def test_a_disk_that_fails_is_told(self) -> None:
        with (
            mock.patch.object(activity.os, "fsync", side_effect=OSError(28, "full")),
            self.assertRaisesRegex(ActivityError, "could not be written: full"),
        ):
            self.activity.write("received", ID)

    def test_lines_that_many_write_at_once_stay_whole(self) -> None:
        def write(number: int) -> None:
            self.activity.write("received", ID, number=number, text="x" * 20_000)

        with ThreadPoolExecutor(8) as pool:
            list(pool.map(write, range(40)))
        found, _ = find_record(self.folders, ID)
        self.assertEqual({x["number"] for x in found.lines}, set(range(40)))

    def test_with_no_activity_there_is_no_record(self) -> None:
        self.assertEqual(find_record(self.folders, ID)[0].lines, [])

    @unittest.skipIf(sys.platform == "win32", "Windows has no file modes")
    def test_only_the_owners_account_can_read_it(self) -> None:
        self.activity.write("received", ID)
        self.assertEqual(stat.S_IMODE(self.file.stat().st_mode), 0o600)


if __name__ == "__main__":
    unittest.main()
