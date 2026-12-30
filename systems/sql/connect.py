"""What a connection of a database gets in with: its address, its user, its password."""

import re
import socket
import ssl
from typing import Any

from base import passwords
from base.ran import call, noted
from systems.sql.answer import NotReachedError

_ANSWERS_SECONDS = 20
# What Python says of an answer in the clear.
_NOT_ENCRYPTED = ("WRONG_VERSION_NUMBER", "RECORD_LAYER_FAILURE", "UNEXPECTED_MESSAGE")
_HOST = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9._-]{0,251}[A-Za-z0-9])?")
_NAME = re.compile(r"[^\x00-\x1f\x7f;={}\[\]\"']{1,128}")


def check_name(key: str, given: str) -> None:
    """Checks a name that goes into the address of a connection.

    Raises:
        ValueError: it could say more than a name there.
    """
    if not _NAME.fullmatch(given):
        raise ValueError(f"{key} has a character that no name here may have")


def check_address(settings: dict[str, Any]) -> None:
    """Checks the server of a connection, and its port when it says one.

    Raises:
        ValueError: what is wrong with them.
    """
    if not _HOST.fullmatch(settings["server"]):
        raise ValueError("server is its name alone, such as dw.example.com")
    port = settings.get("port")
    if port and not (re.fullmatch(r"[0-9]{1,5}", port) and 0 < int(port) < 65536):
        raise ValueError("port is a number between 1 and 65535")


def check_encrypts(server: str, port: int) -> None:
    """Checks that a port answers with encryption, before a driver tries.

    Where there is none a driver waits for minutes, and then says something else.

    Raises:
        NotReachedError: it does not.
    """
    try:
        if encrypts(server, port):
            return
    except OSError:
        # Nobody is there, which a driver says well.
        return
    raise NotReachedError(
        f"{server} does not answer with encryption on its port {port}. If it has"
        " another port for it, the owner writes that one in the connection; if it has"
        " none, the owner chooses none as its Encryption"
    )


def encrypts(server: str, port: int) -> bool:
    """Says whether a port answers with encryption.

    Raises:
        OSError: nobody is there.
    """
    asks = ssl.create_default_context()
    # It is only whether it answers. The driver looks at who it is.
    asks.check_hostname = False
    asks.verify_mode = ssl.CERT_NONE
    where = (server, port)
    with (
        noted(call("socket.create_connection", where, _ANSWERS_SECONDS)),
        socket.create_connection(where, _ANSWERS_SECONDS) as plain,
    ):
        try:
            with noted(f"asks.wrap_socket(plain, server_hostname={server!r})"):
                asks.wrap_socket(plain, server_hostname=server).close()
        except (ssl.SSLEOFError, ConnectionError, TimeoutError):
            return False
        except ssl.SSLError as exc:
            return exc.reason not in _NOT_ENCRYPTED
    return True


def password(of: str) -> str:
    """Returns the password that Windows keeps of a login.

    Raises:
        NotReachedError: there is none, with what the owner does about it.
    """
    try:
        kept = passwords.kept(of)
    except passwords.PasswordError as exc:
        raise NotReachedError(str(exc)) from None
    if kept is None:
        raise NotReachedError(
            "the password of its login is not kept on this machine yet: the owner types"
            " it once, with Password… in this connection's part of the page"
        )
    return kept
