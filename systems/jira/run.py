"""Reads Jira by its REST interface, with the owner's own token.

There is one way to ask, a GET with no body, and `addresses.py` says which of them only
read.
"""

import http.client
import json
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from base import limit, passwords
from base.ran import HIDDEN, noted
from base.systems import Outcome
from base.trust import trusted
from systems.jira.check import Asked, login, read
from systems.sql import answer

_SECONDS = 60
# What is taken from Jira at most, of which the table has only some fields.
_MOST_BYTES = 32 * 1024 * 1024
_ME = Asked("/rest/api/2/myself", [])
_INFO = Asked("/rest/api/2/serverInfo", [])
# What a server says of an address that is longer than it takes, often 8 KB.
_TOO_LONG, _LONG = (400, 414, 431), 4000
_NOT_TAKEN = (
    "Jira did not take the token: it may have ended, or been taken back. The owner"
    " makes another in their profile of Jira, and gives it with Token…"
)
# What it says with no error when a token was not taken, and to nobody in particular.
_AS_TO_NOBODY = (400, 403, 404)
_PIECE = 4096
_SAID_BYTES = 64 * 1024
_MOST_SAID = 1000


class NotReadError(Exception):
    """Jira was not read. It carries what to say."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Follows none: what goes with the token goes only where it was sent."""

    def redirect_request(self, *_: Any) -> None:
        return None


def run(request: dict[str, Any], settings: dict[str, Any], verdict: object) -> Outcome:
    """Reads what a request asks for. It only reads, whatever the verdict."""
    del verdict
    asked = read(request)
    try:
        found = _get(settings, asked)
        if asked.fields:
            return _table(found, asked)
        whole = json.dumps(found, ensure_ascii=False, indent=1)
    except NotReadError as exc:
        return Outcome("failed", str(exc))
    # By pieces and not by lines, since one line may be longer than what fits.
    pieces = range(0, len(whole), _PIECE)
    return answer.joined(whole[at : at + _PIECE] for at in pieces)


def test(settings: dict[str, Any]) -> Outcome:
    """Says whose token it is, and which Jira answers."""
    try:
        me, info = _get(settings, _ME), _get(settings, _INFO)
        said = [
            f"Signed in as {me['displayName']} ({me['name']})",
            f"Jira {info['version']}, {info.get('deploymentType', 'Server')}",
        ]
    except NotReadError as exc:
        return Outcome("failed", str(exc))
    except (KeyError, TypeError):
        return Outcome("failed", "what answered there is not a Jira")
    return Outcome("done", text="\n".join(said))


def _get(settings: dict[str, Any], asked: Asked) -> Any:
    """Returns what Jira answers with, as the data it is.

    Raises:
        NotReadError: it answered something else, or nothing.
    """
    of, _ = login(settings)
    query = urllib.parse.urlencode(asked.query, quote_via=urllib.parse.quote)
    address = settings["address"].rstrip("/") + asked.path + (query and f"?{query}")
    headers = {
        "Authorization": f"Bearer {_token(of)}",
        "Accept": "application/json",
        # The queues of Service Management are not given without it.
        "X-ExperimentalApi": "true",
    }
    sent = urllib.request.Request(address, headers=headers, method="GET")
    # It goes by the machine's proxy, if it has one.
    trusts = urllib.request.HTTPSHandler(context=trusted())
    opener = urllib.request.build_opener(_NoRedirect, trusts)
    # As Python sends them, with those that it adds by itself.
    shown = {"Accept-Encoding": "identity", "Host": sent.host}
    shown |= dict(opener.addheaders) | headers
    shown |= {"Authorization": f"Bearer {HIDDEN}", "Connection": "close"}
    each = [f"{name.title()}: {value}" for name, value in shown.items()]
    line = "\n".join([f"GET {address}", *each])
    why = None
    try:
        seconds = min(_SECONDS, limit.left())
        with noted(line), opener.open(sent, timeout=seconds) as came:
            kind = came.headers.get_content_type()
            who = came.headers.get("X-AUSERNAME")
            data = came.read(_MOST_BYTES + 1)
    except urllib.error.HTTPError as exc:
        with exc:
            why, who = _refused(exc), exc.headers.get("X-AUSERNAME")
        if exc.code not in _AS_TO_NOBODY:
            raise NotReadError(why) from None
    except (OSError, ValueError, http.client.HTTPException) as exc:
        raise NotReadError(_silent(exc)) from None
    if who == "anonymous":
        # Some versions answer so to a token that ended, and not with an error.
        raise NotReadError(f"{_NOT_TAKEN}. Or it is a Jira older than 8.14, with none")
    if who is None and asked is not _ME:
        # A proxy may take that word off. This one fails if it is nobody.
        _get(settings, _ME)
    if why:
        raise NotReadError(why)
    if len(data) > _MOST_BYTES:
        raise NotReadError("it brought too much: ask for a part, or for fewer fields")
    return _data(kind, data)


def _token(of: str) -> str:
    """Returns the token that Windows keeps.

    Raises:
        NotReadError: there is none, with what the owner does about it.
    """
    try:
        kept = passwords.kept(of)
    except passwords.PasswordError as exc:
        raise NotReadError(str(exc)) from None
    again = "the owner gives one, with Token… in this connection's part of the page"
    if kept is None:
        raise NotReadError(f"its token is not kept on this machine yet: {again}")
    token = kept.strip()
    # With anything else Python says what it has, in its error.
    if not re.fullmatch(r"[!-~]+", token):
        raise NotReadError(f"what is kept is not a token: {again}")
    return token


def _data(kind: str, data: bytes) -> Any:
    if not data:
        raise NotReadError("Jira answered with nothing at that address")
    if not re.fullmatch(r"application/(?:[\w.-]+\+)?json", kind):
        page = "a page, maybe to sign in" if kind == "text/html" else "a file"
        raise NotReadError(f"there is {page} at that address, which is not read here")
    try:
        return json.loads(data)
    except (ValueError, RecursionError):
        raise NotReadError("what Jira answered could not be read") from None


def _refused(exc: urllib.error.HTTPError) -> str:
    """Returns why Jira did not give it, in its own words where it has some."""
    if 300 <= exc.code < 400:
        return (
            "it sends to another address, which is not followed: it may be the page to"
            " sign in, or the connection's Address is not the whole of it"
        )
    if exc.code == 401:
        return _NOT_TAKEN
    if exc.code == 429:
        wait = exc.headers.get("Retry-After", "")
        more = f": ask again in {wait} seconds" if wait.isdigit() else ""
        return f"Jira is asked too much, and wants a pause{more}"
    said = _words(exc)
    if exc.code in _TOO_LONG and not said and len(exc.url or "") > _LONG:
        return (
            "the address is too long for Jira, which it is with a long JQL: ask for it"
            " in parts"
        )
    return f"Jira answered {exc.code}" + (f": {said}" if said else "")


def _words(exc: urllib.error.HTTPError) -> str:
    """Returns the messages of an error of Jira."""
    try:
        found = json.loads(exc.read(_SAID_BYTES))
        each = [*found.get("errorMessages", []), *found.get("errors", {}).values()]
        each += filter(None, map(found.get, ("message", "errorMessage")))
    except (OSError, ValueError, AttributeError, TypeError, http.client.HTTPException):
        return ""
    return " ".join(" ".join(map(str, each)).split())[:_MOST_SAID]


def _silent(exc: Exception) -> str:
    reason = getattr(exc, "reason", exc)
    if isinstance(reason, ssl.SSLCertVerificationError):
        return (
            "the server did not prove who it is: its certificate is not trusted on this"
            f" machine ({reason.verify_message})"
        )
    if isinstance(reason, TimeoutError):
        return "Jira did not answer in time: ask for less, or for a part of it"
    if isinstance(reason, http.client.HTTPException):
        return f"what came from Jira was cut or damaged: ask again ({reason!r:.200})"
    return f"Jira was not reached ({type(reason).__name__}): {reason}"


def _table(found: Any, asked: Asked) -> Outcome:
    """Returns the tickets of a search, one line each."""
    start = int(dict(asked.query)["startAt"])
    try:
        issues, total = found["issues"], int(found["total"])
        # The key and the id of a ticket are not among its fields.
        each = [one | (one.get("fields") or {}) for one in issues]
        rows = [
            [one["key"], *(_shown(one.get(x)) for x in asked.fields)] for one in each
        ]
    except (AttributeError, KeyError, TypeError, ValueError):
        raise NotReadError("what Jira answered is not a list of tickets") from None
    outcome = answer.brought([(["key", *asked.fields], rows)], len(rows))
    after = start + outcome.rows
    said = [outcome.why, *(found.get("warningMessages") or [])]
    if not rows and total:
        said.append(f"none after {start}, of {total} tickets")
    elif after < total:
        more = f"--start {after} brings the next ones"
        said.append(f"{outcome.rows} of {total} tickets: {more}")
    absent = [x for x in asked.fields if rows and not any(x in one for one in each)]
    if absent:
        said.append(
            f"Jira gave no {', '.join(absent)} in any of them, which is not the same as"
            " empty: /rest/api/2/field says the id of each field"
        )
    why = ". ".join(filter(None, said)) or None
    return Outcome(outcome.outcome, why, outcome.text, rows=outcome.rows)


def _shown(value: Any) -> Any:
    """Returns a field as one text: the name of what has one, and each of a list."""
    if isinstance(value, list):
        return ", ".join(str(_shown(each)) for each in value)
    if isinstance(value, dict):
        named = ("displayName", "name", "value", "key")
        name = next((value[x] for x in named if value.get(x) is not None), None)
        if name is None:
            return json.dumps(value, ensure_ascii=False)
        inner = value.get("child")
        return f"{name} / {_shown(inner)}" if inner else name
    return value
