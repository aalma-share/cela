"""A lock held by one process, which lets go by itself when that process dies."""

import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from base import folders
from base.lock import HeldError, hold, is_held

HOLDER = """
import sys, time
from pathlib import Path
from base.lock import hold
handle = hold(Path(sys.argv[1]), "held")
print("held", flush=True)
time.sleep(60)
"""


class OneAtATime(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "some" / "lock"

    def test_a_second_one_is_told_and_can_take_it_once_it_is_let_go(self) -> None:
        first = hold(self.path, "it is in use")
        with self.assertRaisesRegex(HeldError, "it is in use"):
            hold(self.path, "it is in use")
        first.close()
        hold(self.path, "it is in use").close()

    def test_one_that_waits_gives_up_at_its_time(self) -> None:
        with hold(self.path, "held"):
            began = time.monotonic()
            with self.assertRaises(HeldError):
                hold(self.path, "held", 0.3)
            self.assertGreaterEqual(time.monotonic() - began, 0.3)

    def test_the_lock_of_a_process_that_is_killed_is_let_go(self) -> None:
        command = [sys.executable, "-c", HOLDER, str(self.path)]
        with subprocess.Popen(
            command, stdout=subprocess.PIPE, cwd=folders.PROGRAM
        ) as process:
            self.assertEqual(process.stdout.readline().strip(), b"held")
            with self.assertRaises(HeldError):
                hold(self.path, "held")
            process.kill()
        hold(self.path, "held", 5).close()

    def test_whether_it_is_held_is_known_without_making_or_keeping_it(self) -> None:
        self.assertFalse(is_held(self.path))
        self.assertFalse(self.path.parent.exists())
        with hold(self.path, "held"):
            self.assertTrue(is_held(self.path))
        self.assertFalse(is_held(self.path))
        hold(self.path, "held").close()

    def test_two_looks_at_once_do_not_take_each_other_for_a_holder(self) -> None:
        hold(self.path, "held").close()
        with ThreadPoolExecutor(8) as pool:
            found = pool.map(lambda _: is_held(self.path), range(2000))
            self.assertFalse(any(found))

    def test_looking_at_it_keeps_nobody_that_waits_a_little_from_taking_it(
        self,
    ) -> None:
        hold(self.path, "held").close()
        over = threading.Event()

        def look() -> None:
            while not over.is_set():
                is_held(self.path)

        looking = threading.Thread(target=look)
        looking.start()
        try:
            for _ in range(20):
                hold(self.path, "held", 2).close()
        finally:
            over.set()
            looking.join()


if __name__ == "__main__":
    unittest.main()
