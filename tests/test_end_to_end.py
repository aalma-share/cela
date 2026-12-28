"""The page in a process of its own, asked as the browser asks it, and the command."""

import contextlib
import json
import subprocess
import unittest
import urllib.request
from collections.abc import Iterator

from tests.machine import WEB_CHECK, Machine


class ThePage(Machine):
    @contextlib.contextmanager
    def opened(self) -> Iterator[subprocess.Popen]:
        process = self.start("page")
        try:
            self.address = process.stdout.readline().strip().decode()
            yield process
        finally:
            process.terminate()
            process.communicate(timeout=20)

    def ask(self, route: str, given: object = None) -> dict:
        headers = {}
        if given is not None:
            origin = self.address[: self.address.index("/", len("http://"))]
            headers = {"Origin": origin, "Content-Type": "application/json"}
        body = None if given is None else json.dumps(given).encode("ascii")
        asked = urllib.request.Request(self.address + route, body, headers)
        with urllib.request.urlopen(asked, timeout=20) as response:
            return json.loads(response.read())

    def mark(self) -> str:
        return self.ask("state")["marks"]["network"]

    def test_what_is_changed_in_it_holds_from_the_next_request(self) -> None:
        with self.opened():
            new = {"type": "network", "was": None, "name": "web-check"}
            new |= {"hosts": "*.example.com", "mark": self.mark()}
            self.ask("save", new)
            self.assertIn("web-check\n  system:", self.cela("list")[1])
            self.assertEqual(self.ask("test", {"was": "web-check"})["outcome"], "done")
            asked = ("ask", "web-check", "host.example.com")
            self.assertEqual(self.cela(*asked)[0], 0)
            paused = {"was": "web-check", "paused": True, "mark": self.mark()}
            self.ask("pause", paused)
            self.assertIn("it is paused", self.cela(*asked)[1])
        names = {path.name[10:] for path in self.here.activity.iterdir()}
        self.assertEqual(names, {".jsonl", ".page.jsonl"})

    def test_it_says_at_once_that_a_request_runs_and_that_it_was_cut(self) -> None:
        self.connect(WEB_CHECK)
        with self.opened():
            with urllib.request.urlopen(self.address + "live", timeout=20) as live:
                process = self.start("ask", "web-check", "hangs.example.com")
                while self.ask("state")["running"] != 1:
                    live.readline()
                rows = self.ask("activity?days=1")["rows"]
                self.assertEqual([row["state"] for row in rows], ["running"])
                process.kill()
                self.ended(process)
                while self.ask("state")["running"]:
                    live.readline()
            rows = self.ask("activity?days=1")["rows"]
            self.assertEqual([row["state"] for row in rows], ["unfinished"])

    def test_it_ends_by_itself_once_its_window_is_closed(self) -> None:
        with self.opened() as process:
            # What a window keeps open.
            with urllib.request.urlopen(self.address + "live", timeout=20) as live:
                self.assertEqual(live.readline(), b"data: changed\n")
                self.assertIsNone(process.poll())
            self.assertEqual(process.wait(30), 0)

    def test_only_one_is_open(self) -> None:
        with self.opened():
            status, _, errors = self.cela("page")
            self.assertEqual(status, 1)
            self.assertIn("the page is open already", errors)


if __name__ == "__main__":
    unittest.main()
