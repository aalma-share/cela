"""The images of a work item: in its texts, in its comments and attached to it.

An answer is text, so each image is left in a file for the agent to open. Whoever writes
in a work item chooses the names and the addresses in it: an address is made again from
the id in it, a name never becomes a path, and what a file is, its first bytes say.
"""

import html
import json
import re
import tempfile
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, urlsplit

from base import files, limit
from base.names import secret_file
from base.systems import Outcome
from systems.azure import cli, session
from systems.devops.commands import AUDIENCE, HOST, NO_PAGE

MOST = 20
MOST_BYTES = 10 * 1024 * 1024
# What is left of a request's time, so that what was found by then is told.
_TO_TELL_SECONDS = 20
_GUID = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
_ATTACHED = re.compile(
    rf"(https://[^\s\"'<>()?#]{{1,300}})/_apis/wit/attachments/({_GUID})"
    r"(\?[^\s\"'<>()#]{0,1000})?",
    re.IGNORECASE,
)
_LINK = re.compile(r"\bhref\s*=\s*(?:\"[^\"]*\"|'[^']*'|[^\s>]+)", re.IGNORECASE)
# An image as a text usually shows it, in HTML and in Markdown: only to count those that
# are kept elsewhere, since one written in any other way has its address all the same.
_SHOWN = re.compile(
    r"<img\b(?:\"[^\"]*\"|'[^']*'|[^>\"'])*|!\[[^\[\]\n]*\]\(\s*[^)\s]*", re.IGNORECASE
)
_ENDINGS = {".png", ".jpg", ".jpeg", ".jpe", ".jfif", ".gif", ".webp"}
# What follows the dot of a name such as "error v1.2" may say nothing of what it is.
_ENDING = re.compile(r"\.[a-z][a-z0-9]*")
_ATTACHED_TO_IT = "attached"
# How many of those left out are said one by one.
_SAID = 20
_COMMENTS = "7.1-preview.4"


@dataclass(frozen=True)
class _Attached:
    """Something attached, as the work item says it.

    Attributes:
        id: its id, which goes in its address.
        project: the id of its project, or nothing where its address has none.
        name: the name that somebody gave it, or nothing. In a text it may come cut.
        where: the part of the work item it is in.
    """

    id: str
    project: str
    name: str
    where: str


class _NotReadError(Exception):
    """Azure DevOps did not give it, with the reason."""


def images(
    number: str,
    organization: str,
    folder: Path,
    az: Callable[[list[str]], cli.Ran],
    ran: list[dict[str, Any]],
) -> Outcome:
    """Leaves the images of a work item in a folder, and says where each one is.

    Args:
        number: the work item's.
        organization: the connection's.
        folder: where they go. It is made if there are any.
        az: runs one command of the Azure CLI, and writes it down in `ran`.
        ran: what ran.
    """
    until = time.monotonic() + limit.left(_TO_TELL_SECONDS)
    look = _Look(organization.lower(), az, until)
    try:
        found = look.of_the_item(number)
    except _NotReadError as exc:
        return Outcome("failed", str(exc), ran=ran)
    left: list[str] = []
    try:
        look.of_the_comments(number, found)
    except _NotReadError as exc:
        left.append(f"comments that could not be read: {exc}")
    if look.elsewhere:
        left.append(
            f"{look.elsewhere} that a text shows, whose address is not of what is"
            " attached in this organization"
        )
    # The same one may be attached and in a text too, and what is attached comes first:
    # its name is whole.
    each: dict[str, _Attached] = {}
    for one in found:
        each.setdefault(one.id, one)
    saved: list[dict[str, str]] = []
    for one in each.values():
        try:
            path = look.kept(one, folder, len(saved) + 1)
        except _NotReadError as exc:
            left.append(f"{one.name or one.id} ({one.where}): {exc}")
            continue
        # With /, which Windows takes too, and needs nothing before it in JSON.
        saved.append({"file": path.as_posix(), "where": one.where, "name": one.name})
    if len(left) > _SAID:
        left[_SAID:] = [f"and {len(left) - _SAID} more"]
    why = f"left out: {'; '.join(left)}" if left else None
    if not saved:
        none = "no image came of" if left else "there is no image in"
        return Outcome("done", why, f"{none} the work item {number}", ran)
    text = json.dumps(saved, ensure_ascii=False, indent=1)
    return Outcome("done", why, f"open each file to see it\n{text}", ran)


class _Look:
    """Asks for one work item, and for what is attached to it.

    Attributes:
        elsewhere: how many images the texts show that are not attached here.
    """

    def __init__(
        self, own: str, az: Callable[[list[str]], cli.Ran], until: float
    ) -> None:
        self.own, self.az, self.until = own, az, until
        self.project = ""
        self.elsewhere = 0

    def of_the_item(self, number: str) -> list[_Attached]:
        """Returns what is attached to a work item, and what is in its texts."""
        asked = ["boards", "work-item", "show", "--id", number, "--expand", "all"]
        address = f"https://{HOST}/{self.own}"
        asked += ["--organization", address, "--detect", "false", "-o", "json"]
        item = self._json(asked)
        fields = item.get("fields") or {}
        self.project = str(fields.get("System.TeamProject") or "")
        found: list[_Attached] = []
        for relation in item.get("relations") or []:
            if relation.get("rel") == "AttachedFile":
                name = str((relation.get("attributes") or {}).get("name") or "")
                url = str(relation.get("url"))
                found += self._in(url, _ATTACHED_TO_IT, name)
        for field, text in fields.items():
            if isinstance(text, str):
                found += self._shown_in(text, field)
        return found

    def of_the_comments(self, number: str, found: list[_Attached]) -> None:
        """Adds what is in the comments of a work item, page by page."""
        address = (
            f"{quote(self.project, safe='')}/_apis/wit/workItems/{number}/comments"
        )
        more = ""
        while True:
            if time.monotonic() > self.until:
                raise _NotReadError("there was no time for them")
            asked = f"{address}?api-version={_COMMENTS}&$top=200{more}"
            page = self._json([*self._get(asked), "-o", "json"])
            for comment in page.get("comments") or []:
                where = f"comment {comment.get('id')}"
                found += self._shown_in(str(comment.get("text") or ""), where)
            if not page.get("continuationToken"):
                return
            token = quote(str(page["continuationToken"]), safe="")
            more = f"&continuationToken={token}"

    def kept(self, one: _Attached, folder: Path, number: int) -> Path:
        """Leaves an image in a folder, named by its number, and returns where it is.

        Raises:
            _NotReadError: it was left out, with the reason.
        """
        if why := _not_asked_for(one):
            raise _NotReadError(why)
        if number > MOST:
            raise _NotReadError(f"{MOST} is the most that come")
        if time.monotonic() > self.until:
            raise _NotReadError("there was no time for it")
        data = self._brought(one)
        path = folder / f"{number}{_ending(data)}"
        try:
            files.write_new(path, data)
        except OSError as exc:
            raise _NotReadError(f"it could not be written: {exc.strerror}") from None
        return path

    def _brought(self, one: _Attached) -> bytes:
        """Returns an image, once it is sure that it is one."""
        project = f"{one.project}/" if one.project else ""
        address = f"{project}_apis/wit/attachments/{one.id}?api-version=7.1"
        # The folder of the request, which goes with it: only an image is kept.
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            path = Path(folder, "attached")
            read = self.az([*self._get(address), "--output-file", str(path)])
            if read.code:
                raise _NotReadError(session.why(read))
            try:
                size = path.stat().st_size
                if size > MOST_BYTES:
                    raise _NotReadError(
                        f"it has {size:,} bytes, and {MOST_BYTES:,} is the most"
                    )
                data = files.read(path)
            except OSError as exc:
                raise _NotReadError(f"it did not come: {exc.strerror}") from None
        if not _ending(data):
            raise _NotReadError("what it has inside is not an image")
        return data

    def _get(self, address: str) -> list[str]:
        url = f"https://{HOST}/{self.own}/{address}"
        asked = ["rest", "--method", "GET", "--url", url, "--resource", AUDIENCE]
        return [*asked, "--headers", "=".join(NO_PAGE)]

    def _json(self, asked: list[str]) -> dict[str, Any]:
        read = self.az(asked)
        if read.code:
            raise _NotReadError(session.why(read))
        try:
            found = json.loads(read.text)
        except ValueError:
            found = None
        if not isinstance(found, dict):
            raise _NotReadError("Azure DevOps answered with something else")
        return found

    def _shown_in(self, text: str, where: str) -> list[_Attached]:
        """Returns what a text may show, and counts the images kept elsewhere."""
        shown = _SHOWN.findall(text)
        self.elsewhere += sum(not any(self._in(one, where)) for one in shown)
        # What it links to may be any file, and an image inside a link has its own tag.
        return list(self._in(_LINK.sub("", text), where))

    def _in(self, text: str, where: str, name: str = "") -> Iterator[_Attached]:
        """Gives what a text points to that is attached in this organization."""
        for before, one, asked in _ATTACHED.findall(html.unescape(text)):
            try:
                address = urlsplit(before)
            except ValueError:
                continue
            host, parts = address.netloc.lower(), address.path.lower().split("/")[1:]
            if host == HOST and parts[:1] == [self.own]:
                parts = parts[1:]
            elif host != f"{self.own}.visualstudio.com":
                continue
            project = next((x for x in parts if re.fullmatch(_GUID, x)), "")
            given = {key.lower(): each for key, each in parse_qs(asked[1:]).items()}
            named = name or given.get("filename", [""])[0]
            yield _Attached(one.lower(), project, named.strip(), where)


def _not_asked_for(one: _Attached) -> str | None:
    """Returns why something is not even asked for, by the name it has."""
    # A text may give it any name, or part of one: there what it has inside decides.
    if one.where != _ATTACHED_TO_IT:
        return None
    if secret_file(one.name):
        return "its name says that it holds a secret"
    ending = Path(one.name).suffix.lower()
    if _ENDING.fullmatch(ending) and ending not in _ENDINGS:
        return "by its name it is no PNG, JPEG, GIF nor WebP, and nothing else comes"
    return None


def _ending(data: bytes) -> str:
    """Returns how the name of an image ends, by its first bytes, or nothing."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return ".gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return ""
