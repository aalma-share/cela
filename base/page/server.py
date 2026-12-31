"""The page's web server: on this machine alone, for whoever has the key of its address.

The key is new at each start and is part of every address, so another website, another
program or another account of this machine has nothing to ask for. Whatever comes
without it, or from elsewhere, gets not one byte.
"""

import hmac
import json
import secrets
import select
import socket
import socketserver
import sys
import threading
import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from base.errors import CelaError, unforeseen
from base.systems import systems

_STATIC = Path(__file__).resolve().parent / "static"
_FILES = {
    "": ("index.html", "text/html; charset=utf-8"),
    "page.js": ("page.js", "text/javascript; charset=utf-8"),
    "dom.js": ("dom.js", "text/javascript; charset=utf-8"),
    "agent.js": ("agent.js", "text/javascript; charset=utf-8"),
    "charts.js": ("charts.js", "text/javascript; charset=utf-8"),
    "monitor.js": ("monitor.js", "text/javascript; charset=utf-8"),
    "page.css": ("page.css", "text/css; charset=utf-8"),
}
_MAX_POST_BYTES = 64 * 1024
# How often an open window is told of a change, at the most.
_LOOK_SECONDS = 1
# How long with no window open before the page ends: a reload opens one again at once.
_CLOSED_SECONDS = 5


class PageServer(ThreadingHTTPServer):
    """Serves one page, and knows how many of its windows are open."""

    daemon_threads = True
    # Either would let another program take the same port.
    allow_reuse_address = False
    allow_reuse_port = False

    def __init__(self, page: Any) -> None:
        """Listens on a port of its own, for the page it is given."""
        super().__init__(("127.0.0.1", 0), _Handler)
        self.page = page
        self.key = secrets.token_urlsafe(32)
        self.origin = f"http://127.0.0.1:{self.server_port}"
        self.address = f"{self.origin}/{self.key}/"
        self._windows = 0
        # When it ends, unless a window opens before.
        self._ends: float | None = None
        self._guard = threading.Lock()

    def server_bind(self) -> None:
        if sys.platform == "win32":
            # There, another program could take it all the same.
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        # HTTPServer's own also asks the network for this machine's name.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def handle_error(self, request: object, client_address: object) -> None:
        """Says nothing: a window that closes halfway is no failure."""

    def window(self, opened: bool) -> None:
        """Counts the windows that are open."""
        with self._guard:
            self._windows += 1 if opened else -1
            closes = time.monotonic() + _CLOSED_SECONDS
            self._ends = None if self._windows else closes

    def is_closed(self) -> bool:
        """Whether the page was open, and no window of it has been for a while."""
        with self._guard:
            return self._ends is not None and time.monotonic() >= self._ends


def serve(server: PageServer) -> None:
    """Answers until the last window closes, or the owner presses Ctrl+C."""
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        while not server.is_closed():
            time.sleep(0.2)
    finally:
        server.shutdown()
        server.server_close()


class _Handler(BaseHTTPRequestHandler):
    server: PageServer
    # So that one that says nothing does not stay for ever.
    timeout = 30

    def do_GET(self) -> None:
        path, _, query = self.path.partition("?")
        route = self._route(path)
        if route is None:
            return
        if route in _FILES:
            name, kind = _FILES[route]
            data = (_STATIC / name).read_bytes()
            self._send(200, data, kind)
        elif route == "live":
            self._live()
        elif route.startswith("icons/") and route[6:-4] in systems():
            icon = systems()[route[6:-4]].icon()
            self._send(200, icon.read_bytes(), "image/svg+xml")
        else:
            given = {name: values[-1] for name, values in parse_qs(query).items()}
            self._answer(self.server.page.shows.get(route), given)

    def do_POST(self) -> None:
        route = self._route(self.path)
        if route is None:
            return
        # A form of another website cannot send this, even if it knew the address.
        if self.headers.get("Origin") != self.server.origin:
            return
        if self.headers.get("Content-Type") != "application/json":
            return
        length = self.headers.get("Content-Length", "")
        if not length.isdecimal() or int(length) > _MAX_POST_BYTES:
            return
        try:
            given = json.loads(self.rfile.read(int(length)))
        except (ValueError, RecursionError):
            return
        if isinstance(given, dict):
            self._answer(self.server.page.does.get(route), given)

    def _route(self, path: str) -> str | None:
        """Returns what is asked for, or None when nothing is to be answered."""
        self.close_connection = True
        key, slash, route = path.removeprefix("/").partition("/")
        right = hmac.compare_digest(key.encode(), self.server.key.encode())
        if not right or not slash:
            return None
        # Another name for this machine is how a website would reach it.
        if self.headers.get("Host") != urlsplit(self.server.origin).netloc:
            return None
        if self.headers.get("Origin", self.server.origin) != self.server.origin:
            return None
        # The browser says who asks: the page itself, or the owner's own opening.
        if self.headers.get("Sec-Fetch-Site", "none") not in ("none", "same-origin"):
            return None
        return route

    def _answer(
        self, does: Callable[[dict[str, Any]], Any] | None, given: dict[str, Any]
    ) -> None:
        """Answers with what one of the page's functions returns, as JSON."""
        if does is None:
            self._json(404, {"error": "the page has nothing of that name"})
            return
        try:
            self._json(200, does(given))
        except CelaError as exc:
            self._json(409, {"error": str(exc)})
        except Exception as exc:
            self._json(500, {"error": unforeseen(exc)})

    def _json(self, status: int, value: Any) -> None:
        self._send(status, json.dumps(value).encode("ascii"), "application/json")

    def _send(self, status: int, body: bytes, kind: str) -> None:
        self._head(status, kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _head(self, status: int, kind: str) -> None:
        own = self.server.address
        scripts = " ".join(own + name for name in _FILES if name.endswith(".js"))
        self.send_response_only(status)
        self.send_header("Content-Type", kind)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        # Nothing but the page's own files, and no text ever turned into HTML.
        self.send_header(
            "Content-Security-Policy",
            f"default-src 'none'; script-src {scripts}; style-src {own}page.css;"
            f" img-src {own}icons/; connect-src {own}; base-uri 'none';"
            " form-action 'none'; frame-ancestors 'none';"
            " require-trusted-types-for 'script'; trusted-types 'none'",
        )

    def _live(self) -> None:
        """Keeps the request open while its window is, and tells it of each change."""
        self._head(200, "text/event-stream")
        self.end_headers()
        self.server.window(opened=True)
        try:
            seen = None
            while True:
                now = self.server.page.mark()
                if now != seen:
                    self.wfile.write(b"data: changed\n\n")
                    seen = now
                # A window that closes ends the request at once, and that can be read.
                if select.select([self.connection], [], [], _LOOK_SECONDS)[0]:
                    return
        finally:
            self.server.window(opened=False)

    def send_error(self, *_: object, **__: object) -> None:
        """Answers nothing to what is not even a request it knows."""
        self.close_connection = True

    def log_message(self, *_: object) -> None:
        """Writes nothing: an address has the key."""
