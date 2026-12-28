"""Asks a host over HTTPS, and says what happened and never what it sent back.

With the machine's own certificates and proxy, with no login and no cookie.
"""

import http.client
import re
import socket
import ssl
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, wait
from typing import Any

from base import limit
from base.systems import Outcome
from systems.network.check import target

# How long each address of a host has, and how long all that is asked has together: less
# than the request's own time, so that what did answer is always told.
_SECONDS = 10
_ALL_SECONDS = 45
_AT_ONCE = 64


def run(request: dict[str, Any], settings: dict[str, Any], verdict: object) -> Outcome:
    """Asks the host that the request names. It only reads, whatever the verdict."""
    del verdict
    [(_, said)] = _ask_each([target(request, settings)])
    return Outcome("done", text=said)


def test(settings: dict[str, Any]) -> Outcome:
    """Asks every host that the list names whole."""
    hosts = [host for host in settings["hosts"] if not host.startswith("*.")]
    if not hosts:
        why = "every host on its list begins with *., so there is no one name to try"
        return Outcome("failed", why)
    found = _ask_each([(host, "/") for host in hosts])
    said = "\n".join(text for _, text in found)
    silent = sum(not answered for answered, _ in found)
    if silent:
        return Outcome("failed", f"{silent} of {len(hosts)} did not answer", said)
    return Outcome("done", text=said)


def _ask_each(targets: list[tuple[str, str]]) -> list[tuple[bool, str]]:
    """Asks all of them at once, and waits no longer than they have together.

    On a network that drops what it blocks, each one that is blocked takes all its time.
    """
    seconds = min(_ALL_SECONDS, limit.left())
    pool = ThreadPoolExecutor(min(len(targets), _AT_ONCE))
    asked = []
    for host, path in targets:
        lines: list[str] = []
        asked.append((pool.submit(_ask, host, path, lines), lines))
    wait([each for each, _ in asked], seconds)
    # One that is still waiting goes with the process, which ends as soon as it answers.
    pool.shutdown(wait=False, cancel_futures=True)
    found = []
    for (each, lines), (host, path) in zip(asked, targets, strict=True):
        if each.done() and not each.cancelled():
            found.append((each.result(), "\n".join(lines)))
        else:
            silent = f"https://{host}{path}: no answer in {seconds} seconds"
            found.append((False, "\n".join([*lines, silent])))
    return found


def _ask(host: str, path: str, lines: list[str]) -> bool:
    """Says in `lines` what happens, and returns whether the host answered on HTTPS."""
    session = _through_the_proxy(host, lines)
    if session is None:
        try:
            found = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        except (OSError, UnicodeError):
            lines.append(f"{host}: its name does not resolve here")
            return False
        count = f"{len(found)} address{'' if len(found) == 1 else 'es'}"
        lines.append(f"{host}: its name resolves, to {count}")
        session = _connection(host, 443)
    answered = False
    try:
        # With no User-Agent of any kind: the library sends none by itself.
        session.request("GET", path, headers={"Connection": "close"})
        answer = session.getresponse()
        lines.append(f"https://{host}{path}: HTTP {_status(answer.status)}")
        location = answer.getheader("Location")
        if 300 <= answer.status < 400 and location:
            lines.append(f"it redirects to {_redirected(location)}, not followed")
        answered = True
    except ssl.SSLCertVerificationError as exc:
        lines.append(
            f"https://{host}{path}: its certificate is not trusted on this machine"
            f" ({exc.verify_message})"
        )
    except TimeoutError:
        lines.append(f"https://{host}{path}: it did not answer in time")
    except (OSError, http.client.HTTPException) as exc:
        # By its kind only: its text can carry what the other end said.
        kind = type(exc).__name__
        lines.append(f"https://{host}{path}: it does not answer on HTTPS ({kind})")
    finally:
        session.close()
    return answered


def _connection(host: str, port: int) -> http.client.HTTPSConnection:
    context = ssl.create_default_context()
    return http.client.HTTPSConnection(host, port, timeout=_SECONDS, context=context)


def _through_the_proxy(
    host: str, lines: list[str]
) -> http.client.HTTPSConnection | None:
    """Returns the connection through the machine's proxy, when it has one for the host.

    The proxy finds the host's address, which this machine may not be able to.
    """
    proxy = urllib.request.getproxies().get("https")
    if not proxy or urllib.request.proxy_bypass(host):
        return None
    address = urllib.parse.urlsplit(proxy if "://" in proxy else f"http://{proxy}")
    if address.hostname is None:
        return None
    session = _connection(address.hostname, address.port or 8080)
    # The certificate that is checked is still the host's, not the proxy's.
    session.set_tunnel(host, 443)
    lines.append(f"{host}: through this machine's proxy")
    return session


def _status(code: int) -> str:
    """Returns the status with its standard words, never the host's own."""
    try:
        return f"{code} {http.HTTPStatus(code).phrase}"
    except ValueError:
        return str(code)


def _redirected(location: str) -> str:
    """Returns the name of the host a redirect points to, and nothing else of it."""
    try:
        name = urllib.parse.urlsplit(location.strip()).hostname
    except ValueError:
        return "an address that cannot be read"
    if not name:
        return "a path of the same host"
    return name if re.fullmatch(r"[a-z0-9.-]{1,253}", name) else "another host"
