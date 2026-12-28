"""What Network check asks and says, with a stand-in for the host."""

import http.client
import socket
import ssl
import threading
import unittest
from unittest import mock

from base.systems import systems
from systems.network import run


class Answer:
    """A host's answer. Reading its body is a failure of the test."""

    def __init__(self, status: int, location: str | None = None) -> None:
        self.status, self.location = status, location

    def getheader(self, name: str) -> str | None:
        return self.location if name == "Location" else None

    def read(self, *_: object) -> bytes:
        raise AssertionError("the body was read")


class Session:
    """Stands in for the HTTPS connection, and writes down what it is asked."""

    def __init__(self, ending: Answer | Exception) -> None:
        self.ending = ending
        self.asked: list[tuple] = []
        self.closed = False

    def __call__(self, host: str, port: int) -> "Session":
        self.asked.append(("to", host, port))
        return self

    def set_tunnel(self, host: str, port: int) -> None:
        self.asked.append(("tunnel", host, port))

    def request(self, method: str, path: str, headers: dict[str, str]) -> None:
        self.asked.append((method, path, headers))
        if isinstance(self.ending, Exception):
            raise self.ending

    def getresponse(self) -> Answer:
        return self.ending

    def close(self) -> None:
        self.closed = True


class Asking(unittest.TestCase):
    def ask(self, session: Session, proxy: str = "", path: str = "/") -> str:
        request = {"args": ["pypi.org", path], "file": None}
        found = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.0.2.1", 443))]
        with (
            mock.patch.object(run, "_connection", session),
            mock.patch.object(run.socket, "getaddrinfo", return_value=found),
            mock.patch.object(run.urllib.request, "getproxies", lambda: proxies),
            mock.patch.object(run.urllib.request, "proxy_bypass", lambda host: False),
        ):
            proxies = {"https": proxy} if proxy else {}
            outcome = run.run(request, {"hosts": ["pypi.org"]}, "read")
        self.assertEqual((outcome.outcome, outcome.why), ("done", None))
        self.assertTrue(session.closed)
        return outcome.text

    def test_it_says_the_status_and_never_the_body(self) -> None:
        session = Session(Answer(200))
        said = self.ask(session, path="/simple/")
        self.assertIn("https://pypi.org/simple/: HTTP 200 OK", said)
        to, (method, path, headers) = session.asked
        self.assertEqual(to, ("to", "pypi.org", 443))
        self.assertEqual((method, path), ("GET", "/simple/"))
        self.assertEqual(headers, {"Connection": "close"})

    def test_through_the_machines_proxy_the_tunnel_goes_to_the_host(self) -> None:
        session = Session(Answer(204))
        said = self.ask(session, proxy="http://proxy.example.com:3128")
        first, second, _ = session.asked
        self.assertEqual(first, ("to", "proxy.example.com", 3128))
        self.assertEqual(second, ("tunnel", "pypi.org", 443))
        self.assertIn("through this machine's proxy", said)
        self.assertNotIn("proxy.example.com", said)

    def test_a_redirect_is_named_by_its_host_and_not_followed(self) -> None:
        for location, said in (
            ("https://login.example.net/authorize?state=abc", "to login.example.net,"),
            ("HTTPS://user:pass@Elsewhere.example.org/x", "to elsewhere.example.org,"),
            ("/other", "to a path of the same host,"),
            ("https://[broken", "to an address that cannot be read,"),
        ):
            with self.subTest(location):
                session = Session(Answer(302, location))
                found = self.ask(session)
                self.assertIn(said, found)
                self.assertNotIn("state", found)
                self.assertNotIn("pass@", found)
                self.assertEqual(len(session.asked), 2)

    def test_each_failure_says_what_happened_in_its_own_words(self) -> None:
        untrusted = ssl.SSLCertVerificationError(1, "x")
        untrusted.verify_message = "self-signed certificate"
        for failure, said in (
            (untrusted, "is not trusted on this machine (self-signed certificate)"),
            (TimeoutError(), "it did not answer in time"),
            (ConnectionRefusedError(61, "secret"), "HTTPS (ConnectionRefusedError)"),
            (http.client.BadStatusLine("secret"), "on HTTPS (BadStatusLine)"),
        ):
            with self.subTest(type(failure).__name__):
                found = self.ask(Session(failure))
                self.assertIn(said, found)
                self.assertNotIn("secret", found)

    def test_a_name_that_does_not_resolve_is_an_answer_too(self) -> None:
        with (
            mock.patch.object(run.urllib.request, "getproxies", dict),
            mock.patch.object(run.socket, "getaddrinfo", side_effect=socket.gaierror),
        ):
            self.assertFalse(run._ask("pypi.org", "/", said := []))
        self.assertEqual(said, ["pypi.org: its name does not resolve here"])

    def test_the_certificate_is_always_checked(self) -> None:
        session = run._connection("pypi.org", 443)
        self.assertEqual(session._context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(session._context.check_hostname)


class Trying(unittest.TestCase):
    def test_it_asks_every_host_named_whole(self) -> None:
        settings = {"hosts": ["a.example.com", "*.example.net", "b.example.com"]}

        def ask(host: str, path: str, lines: list[str]) -> bool:
            lines.append(host + path)
            return host.startswith("a")

        with mock.patch.object(run, "_ask", ask):
            outcome = run.test(settings)
        self.assertEqual(outcome.outcome, "failed")
        self.assertEqual(outcome.why, "1 of 2 did not answer")
        self.assertEqual(outcome.text, "a.example.com/\nb.example.com/")

    def test_those_that_never_answer_do_not_hide_those_that_do(self) -> None:
        over = threading.Event()
        self.addCleanup(over.set)

        def ask(host: str, path: str, lines: list[str]) -> bool:
            lines.append(f"{host} resolves")
            if host.startswith("b"):
                over.wait(30)
            lines.append(f"{host} answered")
            return True

        names = [f"b{n}.example.com" for n in range(40)] + ["a.example.com"]
        with (
            mock.patch.object(run, "_ask", ask),
            mock.patch.object(run, "_ALL_SECONDS", 0.3),
        ):
            outcome = run.test({"hosts": names})
        self.assertEqual(outcome.why, "40 of 41 did not answer")
        self.assertIn(
            "b0.example.com resolves\nhttps://b0.example.com/: no answer in",
            outcome.text,
        )
        self.assertTrue(outcome.text.endswith("a.example.com answered"))

    def test_all_of_them_fit_in_the_time_of_a_request(self) -> None:
        self.assertLess(run._ALL_SECONDS, systems()["network"].seconds)

    def test_with_only_patterns_it_says_there_is_none_to_try(self) -> None:
        outcome = run.test({"hosts": ["*.example.com"]})
        self.assertEqual(outcome.outcome, "failed")
        self.assertIn("no one name to try", outcome.why)


if __name__ == "__main__":
    unittest.main()
