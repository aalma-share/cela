"""Writing a file whole, and reading one without following a link."""

import os
import stat
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

from base import files


class InAFolder(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.path = self.folder / "some" / "file.json"

    def names(self) -> list[str]:
        return sorted(path.name for path in self.path.parent.iterdir())


class ANewFile(InAFolder):
    def test_it_is_written_whole_and_nothing_else_is_left(self) -> None:
        files.write_new(self.path, b"one\r\ntwo\n")
        self.assertEqual(self.path.read_bytes(), b"one\r\ntwo\n")
        self.assertEqual(self.names(), ["file.json"])

    def test_one_already_there_is_left_as_it_is(self) -> None:
        files.write_new(self.path, b"first")
        with self.assertRaises(FileExistsError):
            files.write_new(self.path, b"second")
        self.assertEqual(self.path.read_bytes(), b"first")
        self.assertEqual(self.names(), ["file.json"])

    def test_one_cut_halfway_leaves_no_file_by_that_name(self) -> None:
        with (
            mock.patch.object(files.os, "fsync", side_effect=OSError("disk full")),
            self.assertRaises(OSError),
        ):
            files.write_new(self.path, b"data")
        self.assertEqual(self.names(), [])

    @unittest.skipIf(sys.platform == "win32", "Windows has no file modes")
    def test_only_the_owners_account_can_read_it_and_its_folder(self) -> None:
        files.write_new(self.path, b"data")
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.path.parent.stat().st_mode), 0o700)


class OneAnotherProgramHolds(InAFolder):
    """An antivirus has each new file open for an instant: Windows does not move it."""

    def held(self, name: str, times: int) -> None:
        real = getattr(os, name)
        left = [PermissionError("in use")] * times

        def move(source: Path, target: Path) -> None:
            if left:
                raise left.pop()
            real(source, target)

        for patch in (
            mock.patch.object(files.sys, "platform", "win32"),
            mock.patch.object(files.time, "sleep"),
            mock.patch.object(files.os, name, side_effect=move),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def test_a_new_one_is_moved_once_it_is_let_go(self) -> None:
        self.held("rename", 3)
        files.write_new(self.path, b"one")
        self.assertEqual(self.path.read_bytes(), b"one")
        self.assertEqual(self.names(), ["file.json"])

    def test_one_that_is_edited_is_replaced_once_it_is_let_go(self) -> None:
        self.path.parent.mkdir()
        self.path.write_bytes(b"one")
        self.held("replace", 3)
        files.write_over(self.path, b"two", b"one")
        self.assertEqual(self.path.read_bytes(), b"two")

    def test_one_that_is_never_let_go_is_said(self) -> None:
        self.held("rename", 1000)
        with self.assertRaises(PermissionError):
            files.write_new(self.path, b"one")
        self.assertEqual(self.names(), [])


class AFileThatIsEdited(InAFolder):
    def test_it_is_replaced_when_it_is_as_it_was_read(self) -> None:
        files.write_over(self.path, b"one", None)
        files.write_over(self.path, b"two", b"one")
        self.assertEqual(self.path.read_bytes(), b"two")
        self.assertEqual(self.names(), ["file.json"])

    def test_it_is_left_when_it_changed_since(self) -> None:
        files.write_over(self.path, b"one", None)
        for read_before in (None, b"another"):
            with (
                self.subTest(read_before=read_before),
                self.assertRaises(files.ChangedError),
            ):
                files.write_over(self.path, b"two", read_before)
            self.assertEqual(self.path.read_bytes(), b"one")

    def test_one_that_was_deleted_since_is_not_made_again(self) -> None:
        self.path.parent.mkdir()
        with self.assertRaises(files.ChangedError):
            files.write_over(self.path, b"two", b"one")
        self.assertEqual(self.names(), [])


class Deleting(InAFolder):
    def test_several_may_delete_the_same_folder_at_once(self) -> None:
        for _ in range(20):
            for name in "abcdef":
                (self.folder / "run" / name / "files").mkdir(parents=True)
                (self.folder / "run" / name / "lock").write_bytes(b"")
            with ThreadPoolExecutor(8) as several:
                done = [
                    several.submit(files.remove_folder, self.folder / "run")
                    for _ in range(8)
                ]
            for each in done:
                self.assertIsInstance(each.exception(), OSError | None)
            # Whatever was left can be deleted by the next one.
            files.remove_folder(self.folder / "run")
            self.assertFalse((self.folder / "run").exists())

    def test_a_read_only_file_is_deleted_too(self) -> None:
        (self.folder / "run").mkdir()
        (self.folder / "run" / "file").write_bytes(b"")
        (self.folder / "run" / "file").chmod(0o400)
        files.remove_folder(self.folder / "run")
        self.assertFalse((self.folder / "run").exists())


class Reading(InAFolder):
    def test_a_regular_file_is_read_up_to_its_limit(self) -> None:
        files.write_new(self.path, b"data")
        self.assertEqual(files.read(self.path, 4), b"data")
        with self.assertRaises(OSError):
            files.read(self.path, 3)

    def test_what_is_not_there_says_so(self) -> None:
        with self.assertRaises(FileNotFoundError):
            files.read(self.path)

    @unittest.skipIf(sys.platform == "win32", "Windows asks for a right to make links")
    def test_a_link_a_folder_and_a_pipe_are_refused(self) -> None:
        files.write_new(self.path, b"data")
        link = self.folder / "link"
        link.symlink_to(self.path)
        pipe = self.folder / "pipe"
        os.mkfifo(pipe)
        for path in (link, self.folder, pipe):
            with self.subTest(path.name), self.assertRaises(OSError):
                files.read(path)


if __name__ == "__main__":
    unittest.main()
