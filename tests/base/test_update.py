"""Putting a version in use, going back to the one before, and what is refused."""

import hashlib
import http.server
import io
import json
import os
import re
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from typing import Any
from unittest import mock

from base import VERSION, files, folders, update
from base.errors import CelaError
from base.folders import Folders
from base.lock import HeldError, hold
from base.update import UpdateError

# That of a folder with nothing in it but what an install makes there.
FILES = hashlib.sha256(b"").hexdigest()
GET = folders.PROGRAM / "install" / "get.ps1"


class Updates(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.here = Folders(self.tmp / "cela")
        self.said: list[str] = []

    def put(self, path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


class PuttingItInUse(Updates):
    def use(self, where: str = VERSION, files: str = FILES) -> None:
        own = self.here.program / where
        self.put(own / "published", json.dumps({"files": files}))
        with mock.patch.object(folders, "PROGRAM", own):
            update.put_in_use(self.said.append)

    def written(self) -> dict[str, Any]:
        return {
            path.relative_to(self.here.program).as_posix(): path.read_bytes()
            for path in self.here.program.rglob("*")
            if path.is_file() and path.name != "published"
        }

    def test_the_first_one_has_no_one_before(self) -> None:
        self.use()
        self.assertEqual(update.in_use(self.here), VERSION)
        self.assertNotIn("before", self.written())
        again = self.written()
        self.use()
        self.assertEqual(self.written(), again)

    def test_what_cannot_be_written_leaves_cela_exe_where_it_was(self) -> None:
        self.put(self.here.program / "in-use", "0.9.0")
        self.put(self.here.program / "cela.exe", "of before")
        write = update._write

        def fails(path: Path, text: str) -> None:
            if path.name == "in-use":
                raise UpdateError("in-use could not be written")
            write(path, text)

        with (
            mock.patch.object(update, "_write", fails),
            self.assertRaisesRegex(UpdateError, "could not be written"),
        ):
            self.use()
        self.assertEqual(self.written()["cela.exe"], b"of before")

    def test_it_is_refused_where_an_install_would_not_leave_it(self) -> None:
        for where, head, why in (
            ("9.0.0", FILES, "this says it is Cela"),
            (VERSION, "main", "does not say the fingerprint"),
        ):
            with self.subTest(where), self.assertRaisesRegex(UpdateError, why):
                self.use(where, head)
        with (
            mock.patch.object(folders, "PROGRAM", self.tmp / "repos" / VERSION),
            self.assertRaisesRegex(UpdateError, "is not where"),
        ):
            update.put_in_use(self.said.append)
        self.assertEqual(self.written(), {})

    def test_one_whose_files_are_not_the_published_ones_changes_nothing(self) -> None:
        self.put(self.here.program / "in-use", "0.0.1")
        self.put(self.here.program / VERSION / "base" / "edited.py", "")
        was = self.written()
        with self.assertRaisesRegex(CelaError, "not as they were published"):
            self.use()
        self.assertEqual(self.written(), was)

    def test_a_config_it_cannot_read_keeps_the_one_in_use(self) -> None:
        self.put(self.here.program / "in-use", "0.0.1")
        self.put(self.here.connections / "host.toml", "[[connection]\n")
        with self.assertRaisesRegex(UpdateError, "it cannot read host.toml"):
            self.use()
        self.assertEqual(update.in_use(self.here), "0.0.1")
        # Going back is not refused for it: that file refuses its connections.
        self.put(self.here.program / "in-use", "9.0.0")
        self.use()
        self.assertEqual(update.in_use(self.here), VERSION)
        self.assertEqual(self.written()["before"].strip(), b"9.0.0")

    def test_while_the_worker_of_before_runs_the_one_in_use_stays(self) -> None:
        self.put(self.here.program / "in-use", "0.9.0")
        lock = self.here.logs / "worker.lock"
        with (
            hold(lock, "held"),
            self.assertRaisesRegex(UpdateError, "close its window"),
        ):
            self.use()
        self.assertEqual(update.in_use(self.here), "0.9.0")
        self.use()
        self.assertEqual(update.in_use(self.here), VERSION)

    def test_when_any_of_its_files_cannot_be_written_the_one_there_was_stays(
        self,
    ) -> None:
        self.put(self.here.program / "0.0.2" / "installed", FILES)
        self.put(self.here.program / "in-use", "0.0.2")
        self.put(self.here.program / "before", "0.0.1")
        real = files.write_again
        for name in ("installed", "cela.cmd", "cela", "before", "in-use"):

            def write(path: Path, data: bytes, name: str = name) -> None:
                if path.name == name:
                    raise PermissionError(13, "it is held")
                real(path, data)

            with (
                self.subTest(name),
                mock.patch.object(files, "write_again", write),
                self.assertRaisesRegex(UpdateError, f"{name} could not be .* is held"),
            ):
                self.use()
            self.assertEqual(update.in_use(self.here), "0.0.2")
            self.assertEqual(self.written()["before"].strip(), b"0.0.1")
            self.assertTrue((self.here.program / "0.0.2" / "installed").exists())
        self.use()
        self.assertEqual(self.written()["before"].strip(), b"0.0.2")

    def test_only_the_one_before_is_kept_besides(self) -> None:
        for number in ("0.0.1", "0.0.2", "0.0.10"):
            self.put(self.here.program / number / "installed", FILES)
        self.put(self.here.program / "in-use", "0.0.10")
        self.put(self.here.program / "before", "0.0.2")
        self.use()
        folders_left = {x.name for x in self.here.program.iterdir() if x.is_dir()}
        self.assertEqual(folders_left, {"0.0.10", VERSION})

    def test_when_one_that_names_a_version_cannot_be_read_none_is_deleted(self) -> None:
        self.put(self.here.program / "0.0.2" / "installed", FILES)
        self.put(self.here.program / "before", "0.0.2")
        real = files.read
        for used in ("0.0.10", VERSION):
            self.put(self.here.program / used / "installed", FILES)
            self.put(self.here.program / "in-use", used)
            was = self.written()
            for name in ("before", "in-use"):

                def read(path: Path, *limit: int, name: str = name) -> bytes:
                    if path.name == name:
                        raise PermissionError(13, "it is held")
                    return real(path, *limit)

                with (
                    self.subTest(name, used=used),
                    mock.patch.object(files, "read", read),
                    self.assertRaisesRegex(UpdateError, f"{name} could not be read"),
                ):
                    self.use()
                self.assertEqual(self.written(), was)


class Published(Updates):
    def publish(self, changes: str, **more: bytes) -> None:
        """Serves the changes where this version says that it came from."""
        there = {"/cela/CHANGES.md": changes.encode()}
        there |= {f"/cela/install/{name}": data for name, data in more.items()}

        class Place(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                self.send_response(200 if self.path in there else 404)
                self.end_headers()
                self.wfile.write(there.get(self.path, b""))

            def log_message(self, *_: object) -> None:
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Place)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.address = f"http://127.0.0.1:{server.server_port}/cela"
        self.says({"address": self.address})

    def says(self, said: dict[str, str]) -> None:
        self.put(self.tmp / "published", json.dumps(said))
        self.enterContext(mock.patch.object(folders, "PROGRAM", self.tmp))


class ANewerOne(Published):
    def test_it_says_what_every_one_above_brings(self) -> None:
        self.publish(
            "# Changes\n\n## 9.10.0\n\n- **Ten**\n\n## 9.9.0\n\n- Nine\n\n"
            f"## {VERSION}\n\n- Old"
        )
        found = update.newer()
        self.assertEqual(found["version"], "9.10.0")
        self.assertEqual(found["changes"], "9.10.0\n\n- Ten\n\n9.9.0\n\n- Nine")

    def test_with_none_above_there_is_nothing_to_say(self) -> None:
        self.publish(f"# Changes\n\n## {VERSION}\n\n- This\n\n## 0.0.1\n\n- Old")
        self.assertIsNone(update.newer())

    def test_one_that_was_not_published_asks_nobody(self) -> None:
        self.assertIsNone(update.newer())

    def test_a_place_that_says_nothing_known_is_told(self) -> None:
        self.publish("<html>Sign in to the network</html>")
        with self.assertRaisesRegex(UpdateError, "does not say which versions"):
            update.newer()
        self.says({"address": self.address + "/elsewhere"})
        with self.assertRaisesRegex(UpdateError, "did not answer"):
            update.newer()


class BringingIt(Published):
    def setUp(self) -> None:
        super().setUp()
        packed = io.BytesIO()
        with zipfile.ZipFile(packed, "w") as zipped:
            zipped.writestr("cela-9.0.0/install.ps1", "exit 0")
        self.zip = packed.getvalue()

    def serve(self, number: str, came: bytes | None = None) -> None:
        script = GET.read_text(encoding="ascii")
        for word, value in (
            ("version", number),
            ("fingerprint", hashlib.sha256(self.zip).hexdigest()),
        ):
            script = re.sub(rf"(?m)^(    \${word} = )'.*'$", rf"\1'{value}'", script)
        given = self.zip if came is None else came
        names = {"get.ps1": script.encode(), f"cela-{number}.zip": given}
        self.publish("", **names)

    def bring(self) -> mock.Mock:
        with mock.patch.object(update, "run_told") as told:
            told.side_effect = lambda command, *_: self.assertTrue(
                Path(command[-1]).is_file()
            )
            update.bring(self.here, self.said.append)
        return told

    def test_it_runs_the_installer_of_what_was_published(self) -> None:
        self.serve("9.0.0")
        with mock.patch.dict(os.environ, {"PSModulePath": "of 7", "CELA_PYTHON": "x"}):
            command, folder, passed, *_ = self.bring().call_args.args
        self.assertEqual(Path(command[-1]), folder / "cela-9.0.0" / "install.ps1")
        self.assertTrue(command[0].endswith("powershell.exe"))
        self.assertNotIn("PSMODULEPATH", map(str.upper, passed))
        self.assertEqual(passed["CELA_PYTHON"], "x")
        self.assertFalse(folder.exists())

    def test_with_none_newer_it_brings_nothing(self) -> None:
        for number in (VERSION, "0.0.1"):
            self.serve(number)
            self.bring().assert_not_called()
            self.assertIn("none newer", self.said[-1])

    def test_one_that_is_not_the_published_one_is_not_installed(self) -> None:
        for came in (self.zip[:-9], self.zip + b"x", b""):
            self.serve("9.0.0", came)
            with self.assertRaisesRegex(UpdateError, "nothing was installed"):
                self.bring()

    def test_a_place_that_does_not_say_it_is_told(self) -> None:
        self.publish("", **{"get.ps1": b"<html>Sign in to the network</html>"})
        with self.assertRaisesRegex(UpdateError, "does not say which version"):
            self.bring()
        self.publish("")
        with self.assertRaisesRegex(UpdateError, "did not answer"):
            self.bring()
        self.says({})
        with self.assertRaisesRegex(UpdateError, "was not published"):
            self.bring()

    def test_a_changed_install_is_not_updated_by_its_own_files(self) -> None:
        self.serve("9.0.0")
        own = self.here.program / VERSION
        self.put(own / "published", json.dumps({"files": "0", "address": self.address}))
        with (
            mock.patch.object(folders, "PROGRAM", own),
            self.assertRaisesRegex(CelaError, "install line"),
        ):
            self.bring()


class GoingBack(Updates):
    def test_with_none_before_that_is_whole_it_says_so(self) -> None:
        self.put(self.here.program / "in-use", VERSION)
        for before in (None, VERSION, "../x", "0.9.0"):
            if before:
                self.put(self.here.program / "before", before)
            with self.subTest(before), self.assertRaisesRegex(UpdateError, "no versi"):
                update.go_back(self.here, self.said.append)

    def test_the_one_before_puts_itself_in_use(self) -> None:
        self.put(self.here.program / "in-use", VERSION)
        self.put(self.here.program / "before", "0.9.0")
        self.put(self.here.program / "0.9.0" / "installed", FILES)
        with mock.patch.object(update, "run_told") as told:
            update.go_back(self.here, self.said.append)
        folder = self.here.program / "0.9.0"
        self.assertEqual(told.call_args.args[:2], (update.use_of(folder), folder))
        with (
            hold(self.here.program / "installing", "held"),
            self.assertRaisesRegex(HeldError, "an install of Cela is running"),
        ):
            update.go_back(self.here, self.said.append)


if __name__ == "__main__":
    unittest.main()
