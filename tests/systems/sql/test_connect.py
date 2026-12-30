"""Whether a port answers with encryption is known before a driver tries."""

import socket
import ssl
import threading
import unittest
from unittest import mock

from base import ran
from systems.sql import connect
from systems.sql.answer import NotReachedError


class Encrypted(unittest.TestCase):
    def answers(self, said: bytes | None) -> int:
        """Returns the port of a server that says that, or nothing and waits."""
        server = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(server.close)

        def answer() -> None:
            one, _ = server.accept()
            self.addCleanup(one.close)
            one.recv(4096)
            if said is not None:
                one.sendall(said)
                one.close()

        threading.Thread(target=answer, daemon=True).start()
        return server.getsockname()[1]

    def test_a_port_in_the_clear_is_said_at_once(self) -> None:
        for label, said in (
            ("it closes", b""),
            ("it says something else", b"220 not what you said\r\n" * 9),
            ("it waits", None),
        ):
            with (
                self.subTest(label),
                mock.patch.object(connect, "_ANSWERS_SECONDS", 1),
                self.assertRaisesRegex(NotReachedError, "does not answer with encrypt"),
            ):
                connect.check_encrypts("127.0.0.1", self.answers(said))

    def test_the_driver_says_the_rest(self) -> None:
        # One that only speaks an older encryption: the alert of a version.
        alert = bytes([21, 3, 1, 0, 2, 2, 70])
        connect.check_encrypts("127.0.0.1", self.answers(alert))
        with socket.create_server(("127.0.0.1", 0)) as gone:
            port = gone.getsockname()[1]
        connect.check_encrypts("127.0.0.1", port)

    def test_it_does_not_look_at_who_it_is(self) -> None:
        ran.taken()
        with (
            mock.patch.object(connect.socket, "create_connection"),
            mock.patch.object(ssl.SSLContext, "wrap_socket", autospec=True) as wrapped,
        ):
            connect.check_encrypts("dw.example.com", 2484)
        self.assertEqual(wrapped.call_args[0][0].verify_mode, ssl.CERT_NONE)
        self.assertEqual(
            [x["command"] for x in ran.taken()],
            [
                "socket.create_connection(('dw.example.com', 2484), 20)",
                "asks.wrap_socket(plain, server_hostname='dw.example.com')",
            ],
        )


if __name__ == "__main__":
    unittest.main()
