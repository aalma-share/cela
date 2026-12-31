"""The page's server: whom it answers, what it tells the browser, and when it ends."""

import contextlib
import io
import json
import re
import socket
import threading
import time
import unittest
from collections.abc import Iterator
from typing import Any
from unittest import mock

from base.errors import CelaError
from base.page import server
from base.page.server import PageServer, serve


class APage:
    """What the server asks of a page."""

    def __init__(self) -> None:
        self.marked = 0
        self.saved: list[dict[str, Any]] = []
        self.shows = {"state": lambda given: {"given": given}}
        self.does = {"save": self.save, "fails": self.fails, "breaks": self.breaks}

    def mark(self) -> int:
        return self.marked

    def save(self, given: dict[str, Any]) -> dict[str, Any]:
        self.saved.append(given)
        return {"saved": True}

    def fails(self, given: dict[str, Any]) -> None:
        raise CelaError("it changed since")

    def breaks(self, given: dict[str, Any]) -> None:
        raise KeyError("a secret")


class Serving(unittest.TestCase):
    def setUp(self) -> None:
        self.page = APage()
        self.server = PageServer(self.page)
        self.said = io.StringIO()
        self.enterContext(contextlib.redirect_stderr(self.said))
        self.thread = threading.Thread(target=serve, args=(self.server,), daemon=True)
        self.enterContext(mock.patch.object(server, "_CLOSED_SECONDS", 0.5))
        self.thread.start()
        self.addCleanup(self.end)
        self.host = self.server.origin.removeprefix("http://")

    def end(self) -> None:
        with mock.patch.object(server, "_CLOSED_SECONDS", 0):
            self.server.window(opened=True)
            self.server.window(opened=False)
            self.thread.join(10)
        self.assertFalse(self.thread.is_alive())

    def send(self, data: bytes) -> bytes:
        """Sends bytes as they are, and returns every byte that comes back."""
        found = b""
        with socket.create_connection(self.server.server_address[:2], 10) as client:
            # It may close before it has taken the whole of what it does not want.
            with contextlib.suppress(OSError):
                client.sendall(data)
                client.shutdown(socket.SHUT_WR)
            with contextlib.suppress(ConnectionError):
                while more := client.recv(65536):
                    found += more
            return found

    def ask(
        self,
        route: str = "",
        method: str = "GET",
        body: bytes = b"",
        key: str | None = None,
        **headers: str | None,
    ) -> bytes:
        """Sends a request as the page's own, but for what is given."""
        own = {"Host": self.host, "Sec-Fetch-Site": "same-origin"}
        if method == "POST":
            own |= {"Origin": self.server.origin, "Content-Type": "application/json"}
            own["Content-Length"] = str(len(body))
        own |= {name.replace("_", "-"): value for name, value in headers.items()}
        path = f"/{self.server.key if key is None else key}/{route}"
        lines = [f"{method} {path} HTTP/1.1"]
        lines += [f"{name}: {value}" for name, value in own.items() if value]
        return self.send("\r\n".join([*lines, "", ""]).encode("latin-1") + body)

    def answer(self, *args: Any, **more: Any) -> tuple[int, Any]:
        head, _, body = self.ask(*args, **more).partition(b"\r\n\r\n")
        return int(head.split()[1]), json.loads(body)


class WhomItAnswers(Serving):
    def test_the_owners_browser_gets_the_page(self) -> None:
        self.assertIn(b"<title>Cela</title>", self.ask())
        self.assertIn(b"<title>Cela</title>", self.ask(Sec_Fetch_Site="none"))
        self.assertEqual(
            self.answer("state?of=a%20day"), (200, {"given": {"of": "a day"}})
        )

    def test_without_the_key_not_one_byte_comes_back(self) -> None:
        right = self.server.key
        for key in ("", "x", right[:-1], right + "x", right.swapcase(), "é"):
            for method in ("GET", "POST"):
                with self.subTest(key=key, method=method):
                    self.assertEqual(self.ask("save", method, b"{}", key=key), b"")
        for path in ("/", "/state", "/favicon.ico", f"/{right}", f"/x/{right}/", "*"):
            with self.subTest(path):
                asked = f"GET {path} HTTP/1.1\r\nHost: {self.host}\r\n\r\n"
                self.assertEqual(self.send(asked.encode()), b"")
        self.assertEqual(self.page.saved, [])

    def test_from_elsewhere_not_one_byte_comes_back(self) -> None:
        port = self.host.partition(":")[2]
        for headers in (
            {"Host": None},
            {"Host": f"localhost:{port}"},
            {"Host": "127.0.0.1"},
            {"Host": f"attacker.example:{port}"},
            {"Origin": "https://attacker.example"},
            {"Origin": "null"},
            {"Origin": f"http://localhost:{port}"},
            {"Sec_Fetch_Site": "cross-site"},
            {"Sec_Fetch_Site": "same-site"},
        ):
            for method in ("GET", "POST"):
                with self.subTest(method=method, **headers):
                    self.assertEqual(self.ask("save", method, b"{}", **headers), b"")
        self.assertEqual(self.page.saved, [])

    def test_a_change_is_taken_only_as_the_page_sends_it(self) -> None:
        for body, headers in (
            (b"{}", {"Origin": None}),
            (b"{}", {"Content_Type": "text/plain"}),
            (b"{}", {"Content_Type": "application/x-www-form-urlencoded"}),
            (b"{}", {"Content_Length": None}),
            (b"{}", {"Content_Length": "-1"}),
            (b"{}", {"Content_Length": "x"}),
            (b"{", {}),
            (b"[]", {}),
            (b"[" * 60000, {}),
            (b'{"a": "' + b"x" * 70000 + b'"}', {}),
        ):
            with self.subTest(body=body[:10], **headers):
                self.assertEqual(self.ask("save", "POST", body, **headers), b"")
        self.assertEqual(self.page.saved, [])
        self.assertEqual(
            self.answer("save", "POST", b'{"a": 1}'), (200, {"saved": True})
        )
        self.assertEqual(self.page.saved, [{"a": 1}])

    def test_what_is_not_a_request_gets_nothing(self) -> None:
        for data in (
            b"\r\n\r\n",
            b"nonsense\r\n\r\n",
            b"GET /\r\n\r\n",
            b"GET / HTTP/9.9\r\n\r\n",
            b"\x16\x03\x01\x02\x00\x01\x00\x01\xfc\x03\x03\r\n\r\n",
            b"GET /" + b"x" * 70000 + b" HTTP/1.1\r\n\r\n",
        ):
            with self.subTest(data[:20]):
                self.assertEqual(self.send(data), b"")
        for method in ("PUT", "DELETE", "OPTIONS", "HEAD", "TRACE"):
            with self.subTest(method):
                self.assertEqual(self.ask(method=method), b"")
        self.assertEqual(self.ask("save", "POST", key="x", Expect="100-continue"), b"")

    def test_a_change_cannot_be_asked_by_an_address(self) -> None:
        self.assertEqual(self.answer("save")[0], 404)
        self.assertEqual(self.answer("state", "POST", b"{}")[0], 404)
        self.assertEqual(self.page.saved, [])

    def test_it_is_on_this_machine_alone_with_a_key_of_its_own(self) -> None:
        self.assertEqual(self.server.server_address[0], "127.0.0.1")
        other = PageServer(self.page)
        self.addCleanup(other.server_close)
        self.assertNotEqual(other.key, self.server.key)
        self.assertGreaterEqual(len(other.key), 43)

    def test_the_key_is_never_said(self) -> None:
        self.ask()
        self.ask("nothing")
        self.send(f"GET /{self.server.key}/ HTTP/9.9\r\n\r\n".encode())
        self.assertEqual(self.said.getvalue(), "")


class WhatItSays(Serving):
    def test_the_browser_is_told_to_run_nothing_but_its_files(self) -> None:
        head = self.ask().partition(b"\r\n\r\n")[0].decode()
        policy = re.search("Content-Security-Policy: (.*)", head)[1]
        own = self.server.address
        for rule in (
            "default-src 'none'",
            f"script-src {own}page.js {own}dom.js {own}agent.js {own}charts.js"
            f" {own}monitor.js;",
            f"style-src {own}page.css;",
            f"connect-src {own};",
            "base-uri 'none'",
            "form-action 'none'",
            "frame-ancestors 'none'",
            "require-trusted-types-for 'script'",
            "trusted-types 'none'",
        ):
            self.assertIn(rule, policy)
        self.assertNotIn("unsafe", policy)
        for line in (
            "Cache-Control: no-store",
            "X-Content-Type-Options: nosniff",
            "Referrer-Policy: no-referrer",
            "Cross-Origin-Resource-Policy: same-origin",
        ):
            self.assertIn(line, head)
        self.assertNotIn("Server:", head)

    def test_only_its_own_files_are_given(self) -> None:
        self.assertIn(b"image/svg+xml", self.ask("icons/azure.svg"))
        for route in (
            "icons/../../base/config.py",
            "icons/nothing.svg",
            "icons/.svg",
            "server.py",
            "../server.py",
            "%2e%2e/server.py",
            "static/page.js",
        ):
            with self.subTest(route):
                self.assertEqual(self.answer(route)[0], 404)

    def test_what_fails_is_said_and_what_nobody_foresaw_not_quoted(self) -> None:
        self.assertEqual(
            self.answer("fails", "POST", b"{}"), (409, {"error": "it changed since"})
        )
        status, said = self.answer("breaks", "POST", b"{}")
        self.assertEqual(status, 500)
        self.assertIn("KeyError", said["error"])
        self.assertNotIn("secret", said["error"])


class WhenItEnds(Serving):
    @contextlib.contextmanager
    def window(self) -> Iterator[socket.socket]:
        """Opens the request that a window of the page keeps open."""
        asked = f"GET /{self.server.key}/live HTTP/1.1\r\nHost: {self.host}\r\n\r\n"
        with socket.create_connection(self.server.server_address[:2], 10) as client:
            client.sendall(asked.encode())
            self.until(client, b"data: changed\n\n")
            yield client

    def until(self, client: socket.socket, what: bytes) -> None:
        found = b""
        while what not in found:
            more = client.recv(4096)
            self.assertTrue(more, found)
            found += more

    def test_a_window_hears_of_each_change(self) -> None:
        with self.window() as client:
            self.page.marked += 1
            self.until(client, b"data: changed\n\n")

    def test_it_goes_on_while_a_window_is_open_and_ends_with_the_last(self) -> None:
        with self.window():
            with self.window():
                pass
            time.sleep(1)
            self.assertTrue(self.thread.is_alive())
        self.thread.join(5)
        self.assertFalse(self.thread.is_alive())

    def test_a_reload_does_not_end_it(self) -> None:
        for _ in range(3):
            with self.window():
                pass
            time.sleep(0.1)
        with self.window():
            time.sleep(1)
            self.assertTrue(self.thread.is_alive())

    def test_it_waits_for_the_first_window_as_long_as_it_takes(self) -> None:
        time.sleep(1)
        self.ask()
        self.assertTrue(self.thread.is_alive())


if __name__ == "__main__":
    unittest.main()
