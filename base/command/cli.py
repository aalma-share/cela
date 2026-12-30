"""The command `cela`: what may be run, and how each thing ends."""

import contextlib
import getpass
import os
import re
import sys
import threading
import time
import webbrowser
from datetime import UTC, datetime
from pathlib import Path

from base import VERSION, folders, passwords, text, update
from base.caller import end_with_the_shell
from base.carry import SECONDS, carry
from base.config import read_app, read_connections
from base.errors import CelaError, unforeseen
from base.folders import Folders
from base.history import delete_old_images, move_what_is_old
from base.names import SECRET_HERE, secret_file
from base.page.page import Page
from base.page.server import PageServer, serve
from base.request import MAX_REQUEST_BYTES, NAME, Answer, Request, new_id
from base.running import settle
from base.systems import systems

# How long the standard input has to end, which it never does if nobody closes it.
_INPUT_SECONDS = 30

USAGE = f"""usage: cela <command>

For the agent:
  list [word]...            the connections there are, or those that match
  ask <connection> [what]... [--file PATH] [--seconds N]
                            asks for something on a connection. SQL goes in a file,
                            and so does what has any of & | < > ^ % or \"
                            With --file - it is read from the standard input, but not
                            from Windows PowerShell 5.1, which changes the accents.
                            It has {SECONDS} seconds unless it asks for more

For the owner:
  page                      opens the page, where the connections are
  sign-in <connection>      keeps the password of a connection that needs one
  update                    brings the newest version, if there is one
  back                      puts the version before the last update in use again

  --version                 the version of Cela"""


class UsageError(Exception):
    """The command was not called as it is used."""


def main(argv: list[str]) -> int:
    """Runs one command.

    Returns:
        0 when it did what it was asked, 1 when it did not, 2 when it was called
        wrongly, and 130 when it was interrupted.
    """
    began = time.monotonic()
    for stream in (sys.stdout, sys.stderr):
        # Whatever code page Windows gives to what it writes.
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    # Everything is caught here and nowhere else: the last line of a traceback can quote
    # what it choked on, an answer among them.
    try:
        return _run(argv, began)
    except UsageError as exc:
        _warn(f"{exc}\n\n{USAGE}" if str(exc) else USAGE)
        return 2
    except CelaError as exc:
        _warn(f"cela: {exc}")
        return 1
    except (KeyboardInterrupt, EOFError):
        _warn("cela: interrupted")
        return 130
    except Exception as exc:
        _warn(f"cela: {unforeseen(exc)}")
        return 1


def _run(argv: list[str], began: float) -> int:
    command, args = (argv[0], argv[1:]) if argv else ("", [])
    if command in ("--version", "version"):
        _say(VERSION)
        return 0
    if command in ("--help", "-h", "help"):
        _say(USAGE)
        return 0
    if command == "use":
        # Only an install runs it: it goes by where this code is, before anything else.
        _no_more(args)
        update.put_in_use(_say)
        return 0
    here = folders.here()
    if command in ("list", "ask"):
        end_with_the_shell()
        return _ask(here, _request(command, args), began)
    if command == "sign-in":
        return _sign_in(here, args)
    if command == "page":
        _no_more(args)
        return _page(here)
    if command == "update":
        _no_more(args)
        update.bring(here, _say)
        return 0
    if command == "back":
        _no_more(args)
        update.go_back(here, _say)
        return 0
    raise UsageError(f"cela has no command {command}" if command else "")


def _no_more(args: list[str]) -> None:
    if args:
        raise UsageError("nothing goes after the command")


def _only_for_the_owner(command: str) -> None:
    """Refuses what is the owner's to do when there is no terminal: the agent's case."""
    # The input alone does not tell: Windows calls NUL, its empty device, a terminal. A
    # program that runs this one and reads what it says leaves the output in a pipe.
    if not all(side and side.isatty() for side in (sys.stdin, sys.stdout)):
        raise CelaError(f"{command} is for the owner, in a terminal")


def _sign_in(here: Folders, args: list[str]) -> int:
    """Keeps in Windows Credential Manager the password of a connection's login."""
    if len(args) != 1:
        raise UsageError("sign-in takes the name of a connection")
    _only_for_the_owner("sign-in")
    connection = read_connections(here).found.get(args[0])
    if connection is None:
        raise CelaError("there is no connection with that name on this machine")
    system = systems()[connection.type]
    login = system.login(connection.settings)
    if login is None:
        _say(f"{connection.name} needs no password")
        return 0
    of, user = login
    asks = f"The {system.password} of {user}, which is not shown: "
    password = getpass.getpass(asks)
    if not password:
        raise CelaError("nothing was typed, so nothing changed")
    passwords.keep(of, user, password)
    _say(
        "kept in Windows Credential Manager, for every connection that signs in there"
        " the same way. Next: Test, in the page"
    )
    return 0


def _page(here: Folders) -> int:
    read_app(here)
    page = Page(here)
    server = PageServer(page)
    try:
        # Its address has a key, which is for the browser alone: an agent may read what
        # a terminal shows.
        if not webbrowser.open(server.address):
            raise CelaError("Windows could not open the browser, so the page ended")
        _say("the page is open in the browser, and ends when its window is closed")
        serve(server)
    finally:
        page.close(_say)
    return 0


def _ask(here: Folders, request: Request, began: float) -> int:
    """Has a request run and gives its answer. Then it ends what others left."""
    answer = carry(here, request, began)
    is_given = _give(_shown(answer))
    try:
        for each in settle(here):
            _warn(f"cela: {each}")
    except CelaError as exc:
        _warn(f"cela: {exc}")
    move_what_is_old(here)
    delete_old_images(here)
    return 0 if is_given and answer.outcome == "done" else 1


def _give(said: str) -> bool:
    """Prints an answer, and says whether somebody was there to read it."""
    try:
        _say(said)
    except OSError:
        # Python would try again as it ends, and say so in the error output.
        with contextlib.suppress(OSError, ValueError):
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return False
    return True


def _shown(answer: Answer) -> str:
    """Returns an answer as the agent reads it: how it ended, then what it brought."""
    lines = [f"outcome: {answer.outcome}"]
    if answer.why is not None:
        lines.append("why: " + answer.why.replace("\n", " "))
    if answer.text is not None:
        lines.append(answer.text)
    return "\n".join(lines)


def _request(command: str, args: list[str]) -> Request:
    try:
        "".join(args).encode("utf-8")
    except UnicodeEncodeError:
        raise CelaError("what was asked is not UTF-8, so nothing was asked") from None
    number = new_id(datetime.now(UTC))
    if command == "list":
        return Request(number, "list", tuple(args))
    if not args or not NAME.fullmatch(args[0]):
        raise UsageError("ask takes the name of a connection first")
    rest = list(args[1:])
    seconds = _taken(rest, "--seconds", "how many, such as --seconds 300")
    if seconds is not None and not re.fullmatch(r"[1-9][0-9]{0,5}", seconds):
        raise UsageError("--seconds takes how many, such as --seconds 300")
    path = _taken(rest, "--file", "the path of a file, or - for the standard input")
    return Request(
        number,
        "ask",
        tuple(rest),
        args[0],
        _file_text(path) if path is not None else None,
        int(seconds) if seconds else None,
    )


def _taken(args: list[str], option: str, takes: str) -> str | None:
    """Takes one of Cela's own options off what was asked, and returns its value."""
    if option not in args:
        return None
    at = args.index(option)
    if at + 1 == len(args):
        raise UsageError(f"{option} takes {takes}")
    value = args[at + 1]
    del args[at : at + 2]
    return value


def _file_text(path: str) -> str:
    """Reads the file of --file, as an editor or a query tool saves it."""
    of = "the standard input" if path == "-" else path
    try:
        if path == "-":
            data = _standard_input(MAX_REQUEST_BYTES + 1)
        else:
            _may_be_read(path)
            with open(path, "rb") as handle:
                data = handle.read(MAX_REQUEST_BYTES + 1)
    except OSError as exc:
        raise CelaError(f"{of} cannot be read: {exc.strerror}") from None
    if len(data) > MAX_REQUEST_BYTES:
        raise CelaError(f"{of} is over the {MAX_REQUEST_BYTES} bytes of a request")
    utf16 = data[:2] in (b"\xff\xfe", b"\xfe\xff")
    try:
        return data.decode("utf-16" if utf16 else "utf-8-sig")
    except UnicodeDecodeError:
        raise CelaError(f"{of} is not UTF-8: save it as UTF-8") from None


def _may_be_read(path: str) -> None:
    """Refuses a file that is not a question, since a refusal or a server may repeat it.

    Raises:
        CelaError: its name says that it has a secret, it is in Cela's own folder, or it
            is in another machine, to which Windows would sign in to look.
    """
    # Before anything looks at it, since Windows would sign in to look.
    typed = path.replace("/", "\\")
    if typed.startswith("\\\\") or "\\??\\" in typed:
        raise CelaError(f"{path} is in another machine: --file takes one of this one")
    real = Path(path).resolve()
    # A disk with no letter is written so too, and is of this machine.
    if re.match(r"\\\\(?!\?\\(?!UNC))", str(real)):
        raise CelaError(
            f"{path} is in another machine, by a drive of the network: copy it here"
        )
    if secret_file(path, SECRET_HERE) or secret_file(str(real), SECRET_HERE):
        raise CelaError(f"the name of {path} says that it holds a secret")
    if real.is_relative_to(folders.here().root.resolve()):
        raise CelaError(f"{path} is in Cela's own folder, which is the owner's")


def _standard_input(most: int) -> bytes:
    """Reads the standard input to its end, or to the most that is wanted of it.

    Raises:
        CelaError: it is closed, or did not end in time.
        OSError: it could not be read to its end.
    """
    if sys.stdin is None:
        raise CelaError("the standard input is closed, so nothing was asked")
    data, failed, ended = bytearray(), [], threading.Event()

    def read() -> None:
        # Not by its buffer, whose lock Python would wait for as this command ends.
        try:
            while len(data) < most and (more := sys.stdin.buffer.raw.read(65536)):
                data.extend(more)
        except OSError as exc:
            failed.append(exc)
        ended.set()

    threading.Thread(target=read, daemon=True).start()
    ends = time.monotonic() + _INPUT_SECONDS
    # By turns, so that Ctrl+C is heard on Windows.
    while not ended.wait(0.05):
        if time.monotonic() >= ends:
            raise CelaError(
                f"the standard input did not end in {_INPUT_SECONDS} seconds, so"
                " nothing was asked"
            )
    if failed:
        # Half of what was asked is never taken for the whole.
        raise failed[0]
    return bytes(data[:most])


def _say(said: str) -> None:
    text.write(said, sys.stdout)


def _warn(said: str) -> None:
    # Whoever reads this may be gone, and what was being done goes on.
    with contextlib.suppress(OSError):
        text.write(said, sys.stderr)
