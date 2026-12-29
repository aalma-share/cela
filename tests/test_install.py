"""What the text of the two scripts can tell, and what a version is packaged as.

That they install is proven on Windows.
"""

import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from base import VERSION, folders, integrity
from base.folders import PROGRAM, Folders

INSTALL = (PROGRAM / "install.ps1").read_text(encoding="utf-8")
GET = (PROGRAM / "install" / "get.ps1").read_text(encoding="utf-8")


def lines_of(text: str) -> list[str]:
    """Returns the lines that are not empty, without their comments."""
    without = (re.sub(r"(^|\s)#.*$", "", line).strip() for line in text.splitlines())
    return [line for line in without if line]


class PowerShell(unittest.TestCase):
    def test_what_5_1_would_read_wrongly_is_not_there(self) -> None:
        for text in (INSTALL, GET):
            # With no mark it reads a file in the machine's own encoding.
            self.assertTrue(text.isascii())
            for line in lines_of(text):
                with self.subTest(line[:60]):
                    self.assertNotRegex(line, r"&&|\|\||\?\?|\?\.")

    def test_every_bracket_and_quote_is_closed(self) -> None:
        for text in (INSTALL, GET):
            self.assertEqual(_left_open("\n".join(lines_of(text))), [])

    def test_the_status_of_every_program_is_read_before_the_next_one(self) -> None:
        lines = lines_of(INSTALL)
        calls = [n for n, line in enumerate(lines) if line.startswith("& ")]
        self.assertEqual(len(calls), 3)
        for number in calls:
            with self.subTest(lines[number]):
                self.assertIn("$LASTEXITCODE", lines[number + 1])

    def test_only_its_own_code_marks_a_version_and_puts_it_in_use(self) -> None:
        text = "\n".join(lines_of(INSTALL))
        places = [text.index(part) for part in ("-m venv", "cela.pth", "-m base use")]
        self.assertEqual(places, sorted(places))
        self.assertNotRegex(
            text, r"(Set-Content|Out-File|WriteAllText).*(in-use|installed)"
        )

    def test_the_files_go_back_with_no_mark_and_the_venv_stays(self) -> None:
        text = "\n".join(lines_of(INSTALL))
        begins = text.index("if ($isThere -and (Compare-Object -CaseSensitive")
        back = text[begins : text.index("if (-not $isThere) {", begins)]
        places = [back.index(part) for part in ("'installed'", "'.venv'", "Copy-Item")]
        self.assertEqual(places, sorted(places))
        self.assertNotIn("-LiteralPath $own -Recurse", back)

    def test_it_changes_no_policy_runs_no_test_and_takes_no_module_from_here(
        self,
    ) -> None:
        text = "\n".join(lines_of(INSTALL))
        self.assertNotIn("Set-ExecutionPolicy", text)
        self.assertNotIn("unittest", text)
        self.assertEqual(text.count(" -m "), text.count(" -I -m "))
        self.assertEqual(text.count("'-m'"), text.count("'-I', '-m'"))


@unittest.skipUnless((PROGRAM / ".git").exists(), "only in the repository")
class APackage(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.zip = self.folder / "install" / f"cela-{VERSION}.zip"
        listed = ["git", "-C", str(PROGRAM), "ls-files", "-z", "-co"]
        said = subprocess.run(
            [*listed, "--exclude-standard"], check=True, stdout=subprocess.PIPE
        ).stdout.decode("utf-8")
        for name in filter(None, said.split("\0")):
            if (PROGRAM / name).is_file():
                (self.folder / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(PROGRAM / name, self.folder / name)
        (self.folder / "install" / "cela-0.0.1.zip").touch()
        self.git("init", "-q")
        self.git("add", "-A")
        self.package("https://example.com/cela/")

    def git(self, *asked: str) -> None:
        told = ["git", "-C", str(self.folder), *asked]
        subprocess.run(told, check=True, capture_output=True)

    def package(self, *address: str) -> None:
        script = self.folder / "install" / "package.py"
        subprocess.run(
            [sys.executable, str(script), *address], check=True, capture_output=True
        )

    def script(self) -> str:
        return (self.folder / "install" / "get.ps1").read_text(encoding="ascii")

    def test_the_line_brings_the_file_by_its_fingerprint(self) -> None:
        packed = hashlib.sha256(self.zip.read_bytes()).hexdigest()
        for line in (
            f"$version = '{VERSION}'",
            "$address = 'https://example.com/cela'",
            f"$fingerprint = '{packed}'",
        ):
            self.assertIn(f"    {line}\n", self.script())
        self.assertEqual(list(self.zip.parent.glob("*.zip")), [self.zip])

    def test_the_same_files_give_the_same_zip_and_only_what_is_staged_goes(
        self,
    ) -> None:
        before = self.zip.read_bytes(), self.script()
        (self.folder / "base" / "new.py").touch()
        self.package("https://example.com/cela")
        self.assertEqual((self.zip.read_bytes(), self.script()), before)
        self.git("add", "-A")
        self.package("https://example.com/cela")
        self.assertNotEqual(self.zip.read_bytes(), before[0])

    def test_with_no_address_it_is_the_one_that_the_readme_gives(self) -> None:
        self.package()
        [address] = re.findall(r"(?m)^    \$address = '(.+)'$", self.script())
        line = f"irm {address}/install/get.ps1 | iex\n"
        self.assertIn(line, (PROGRAM / "README.md").read_text(encoding="utf-8"))
        self.assertIn(line, self.script())

    def test_it_has_what_runs_and_nothing_of_how_it_is_made(self) -> None:
        with zipfile.ZipFile(self.zip) as packed:
            top = {name.split("/")[1] for name in packed.namelist()}
            inside = {name.partition("/")[2] for name in packed.namelist()}
            said = json.loads(packed.read(f"cela-{VERSION}/published"))
        self.assertEqual(
            top,
            {"base", "systems", "docs", "install.ps1", "published"}
            | {"README.md", "CHANGES.md"},
        )
        docs = {name for name in inside if name.startswith("docs/")}
        self.assertEqual(docs, {"docs/connections.md", "docs/what-may-run.md"})
        self.assertEqual(said["version"], VERSION)
        self.assertRegex(said["files"], "^[0-9a-f]{64}$")
        self.assertEqual(said["address"], "https://example.com/cela")

    def test_what_an_install_looks_at_is_what_was_packaged(self) -> None:
        with zipfile.ZipFile(self.zip) as packed:
            packed.extractall(self.folder / "program")
        own = self.folder / "program" / VERSION
        own.with_name(f"cela-{VERSION}").rename(own)
        here = Folders(self.folder)
        with mock.patch.object(folders, "PROGRAM", own):
            self.assertIsNotNone(integrity.look(here, now=True))
            with (own / "docs" / "connections.md").open("ab") as file:
                file.write(b" ")
            with self.assertRaises(integrity.ChangedInstallError):
                integrity.look(here, now=True)

    def test_the_zip_of_the_repository_is_the_one_that_its_line_asks_for(self) -> None:
        said = dict(re.findall(r"(?m)^    \$(\w+) = '(.*)'$", GET))
        packed = PROGRAM / "install" / f"cela-{said['version']}.zip"
        found = hashlib.sha256(packed.read_bytes()).hexdigest()
        self.assertEqual(found, said["fingerprint"])


class TheSearchForNames(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "published"
        self.listed = Path(tmp.name) / "names.txt"
        self.folder.mkdir()
        self.listed.write_text("# people\n\n\\bsmith\\b\n", encoding="utf-8")
        (self.folder / "a.md").write_text("A locksmith.\n", encoding="utf-8")

    def search(self) -> tuple[int, str]:
        ran = subprocess.run(
            [sys.executable, "-", self.folder, self.listed],
            input=(PROGRAM / "install" / "look_for_names.py").read_bytes(),
            capture_output=True,
        )
        return ran.returncode, ran.stdout.decode("utf-8")

    def test_what_has_none_of_them_goes_through(self) -> None:
        self.assertEqual(self.search()[0], 0)

    def test_one_is_found_in_a_text_a_path_and_a_zip_and_is_not_said(self) -> None:
        (self.folder / "b.md").write_text("one\nBy Smith\n", encoding="utf-8")
        (self.folder / "smith.txt").touch()
        with zipfile.ZipFile(self.folder / "c.zip", "w") as packed:
            packed.writestr("d.md", "SMITH")
        status, said = self.search()
        self.assertEqual(status, 1)
        for where in ("b.md, line 2", "smith.txt, line 0", "c.zip: d.md, line 1"):
            self.assertIn(where, said)

    def test_however_the_list_and_the_file_are_saved(self) -> None:
        self.listed.write_text("\\bsmith\nlévy\n", encoding="utf-8-sig")
        (self.folder / "u.txt").write_text("By Smith", encoding="utf-16")
        (self.folder / "n.txt").write_text("Le\u0301vy", encoding="utf-8")
        with zipfile.ZipFile(self.folder / "C.ZIP", "w") as packed:
            packed.writestr("x", "Smith")
        self.assertIn("3 found", self.search()[1])

    def commit(self, name: str) -> None:
        git = ["git", "-C", str(self.folder), "-c", f"user.name={name}"]
        git += ["-c", "user.email=j@example.com", "-c", "commit.gpgsign=false"]
        for asked in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "One"]):
            subprocess.run([*git, *asked], check=True, capture_output=True)

    def test_who_signed_a_commit_is_looked_at_too(self) -> None:
        self.commit("J Smith")
        status, said = self.search()
        self.assertEqual(status, 1)
        self.assertIn("the commits, line 1", said)

    def test_what_a_later_commit_took_out_is_found(self) -> None:
        (self.folder / "b.md").write_text("By Smith\n", encoding="utf-8")
        self.commit("Cela")
        (self.folder / "b.md").unlink()
        self.commit("Cela")
        status, said = self.search()
        self.assertEqual(status, 1)
        self.assertIn("the commits, line", said)

    def test_with_no_list_it_does_not_say_that_all_is_well(self) -> None:
        self.listed.write_text("# nobody\n", encoding="utf-8")
        self.assertEqual(self.search()[0], 1)


def _left_open(text: str) -> list[str]:
    """Returns what a PowerShell text opens and does not close, outside its strings."""
    pairs = {")": "(", "}": "{", "]": "["}
    stack: list[str] = []
    at = 0
    while at < len(text):
        char = text[at]
        if char == "'":
            at = text.index("'", at + 1)
        elif char == '"':
            at += 1
            while text[at] != '"':
                at += 2 if text[at] == "`" else 1
        elif char in "({[":
            stack.append(char)
        elif char in pairs and (not stack or stack.pop() != pairs[char]):
            return [f"{char} at {at}"]
        at += 1
    return stack


if __name__ == "__main__":
    unittest.main()
