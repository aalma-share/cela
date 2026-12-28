"""A driver goes whole in a folder of its own, from files that are the reviewed ones."""

import hashlib
import io
import subprocess
import tempfile
import unittest
import zipfile
from dataclasses import replace
from pathlib import Path
from unittest import mock

from base import drivers
from base.drivers import Driver, DriverError, File
from base.folders import Folders
from base.systems import systems

_ABOUT = "Metadata-Version: 2.1\nName: cela-try\nVersion: 1.0\n"
_WHEEL = "Wheel-Version: 1.0\nGenerator: x\nRoot-Is-Purelib: true\nTag: py3-none-any\n"


class AnInstall(unittest.TestCase):
    """With a folder of this machine in the place of PyPI, with one package in it."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        here = Path(tmp.name).resolve()
        self.folders, self.temp = Folders(here / "cela"), here / "temp"
        self.temp.mkdir()
        self.listed, page = here / "requirements.txt", here / "simple" / "cela-try"
        page.mkdir(parents=True)
        self.wheel = page / "cela_try-1.0-py3-none-any.whl"
        self.bring("there = True\n")
        link = f'<a href="{self.wheel.name}">{self.wheel.name}</a>'
        (page / "index.html").write_text(link, encoding="utf-8")
        index = page.parent.as_uri()
        self.enterContext(mock.patch.object(drivers, "_INDEX", index))
        names = {"name": "cela-try", "version": "1.0", "module": "cela_try"}
        about = dict.fromkeys(("maker", "licence", "size", "page"), "x")
        self.driver = Driver(id="try", listed=self.listed, **names, **about)

    def bring(self, code: str) -> None:
        """Leaves the package with this code, and lists its fingerprint."""
        with zipfile.ZipFile(self.wheel, "w") as file:
            file.writestr("cela_try.py", code)
            inside = "cela_try-1.0.dist-info"
            file.writestr(f"{inside}/METADATA", _ABOUT)
            file.writestr(f"{inside}/WHEEL", _WHEEL)
            file.writestr(f"{inside}/RECORD", "")
        mark = hashlib.sha256(self.wheel.read_bytes()).hexdigest()
        self.listed.write_bytes(f"cela-try==1.0 --hash=sha256:{mark}\n".encode())

    def install(self) -> None:
        drivers.install(self.folders, self.driver, self.temp)

    def test_its_own_python_has_it_and_nothing_of_the_programs(self) -> None:
        self.assertFalse(self.driver.is_installed(self.folders))
        self.install()
        self.assertTrue(self.driver.is_installed(self.folders))
        python = self.driver.python(self.folders)
        code = (
            "import cela_try, importlib.util as u;"
            " print(cela_try.there, u.find_spec('cryptography'), u.find_spec('pip'))"
        )
        ran = subprocess.run([python, "-I", "-c", code], capture_output=True, text=True)
        self.assertEqual(ran.stdout.split(), ["True", "None", "None"])

    def test_a_file_that_is_not_the_reviewed_one_is_not_installed(self) -> None:
        listed = self.listed.read_text(encoding="utf-8")
        self.bring("there = False\n")
        self.listed.write_text(listed, encoding="utf-8")
        with self.assertRaisesRegex(DriverError, "DO NOT MATCH THE HASHES"):
            self.install()
        self.assertFalse(self.driver.is_installed(self.folders))

    def test_one_that_does_not_load_counts_as_missing(self) -> None:
        self.bring("raise ImportError('a part of Windows is missing')\n")
        with self.assertRaisesRegex(DriverError, "does not load: ImportError: a part"):
            self.install()
        self.assertFalse(self.driver.is_installed(self.folders))

    def test_another_list_of_files_is_another_folder(self) -> None:
        before = self.driver.folder(self.folders)
        self.listed.write_bytes(self.listed.read_bytes().replace(b"\n", b"\r\n"))
        self.assertEqual(self.driver.folder(self.folders), before)
        self.bring("there = 2\n")
        self.assertNotEqual(self.driver.folder(self.folders), before)

    def besides(self, packed: dict[str, str] | None = None) -> File:
        """Gives the driver a file more: one alone, or a zip with what it has inside."""
        at = self.temp.parent / "there"
        at.write_bytes(b"a driver of Java")
        if packed:
            with zipfile.ZipFile(at, "w") as file:
                for name, text in packed.items():
                    file.writestr(name, text)
        mark = hashlib.sha256(at.read_bytes()).hexdigest()
        # Of this machine, since there is no maker to ask here.
        address = at.as_uri().replace("file:///", "file://localhost/")
        file = File("java", address, mark, unpacked=bool(packed))
        self.driver = replace(self.driver, besides=(file,))
        return file

    def test_what_is_no_package_goes_beside_it(self) -> None:
        self.besides()
        self.install()
        folder = self.driver.folder(self.folders)
        self.assertEqual((folder / "java").read_bytes(), b"a driver of Java")
        self.besides({"jre-25/bin/java": "x", "jre-25/release": "25"})
        # Another file is another folder: the one before stays as it was.
        self.assertFalse(self.driver.is_installed(self.folders))
        self.install()
        there = self.driver.folder(self.folders) / "java"
        self.assertEqual((there / "release").read_text(), "25")
        self.assertEqual((there / "bin" / "java").read_text(), "x")
        self.assertEqual(list(self.temp.iterdir()), [])

    def test_one_that_is_not_the_reviewed_one_or_does_not_come_stays_out(self) -> None:
        file = self.besides()
        for odd, why in (
            (replace(file, sha256="0" * 64), "localhost has it, is not the reviewed"),
            (replace(file, address=file.address + "x"), "did not come from localhost"),
        ):
            self.driver = replace(self.driver, besides=(odd,))
            with self.assertRaisesRegex(DriverError, why):
                self.install()
            self.assertFalse(self.driver.is_installed(self.folders))

    def test_one_that_is_cut_halfway_is_not_told_as_another(self) -> None:
        self.besides()
        came = io.BytesIO(b"a driver")
        came.headers = {"Content-Length": "16"}
        why = "did not come whole from localhost: 8 bytes of 16"
        with (
            mock.patch.object(drivers.urllib.request, "urlopen", return_value=came),
            self.assertRaisesRegex(DriverError, why),
        ):
            self.install()
        self.assertFalse(self.driver.is_installed(self.folders))

    def test_one_made_by_another_python_counts_as_missing(self) -> None:
        self.install()
        with mock.patch.object(drivers.sys, "base_prefix", "/another/python"):
            self.assertFalse(self.driver.is_installed(self.folders))


class EveryDriver(unittest.TestCase):
    def test_each_file_it_brings_has_its_exact_version_and_fingerprint(self) -> None:
        found = [x for system in systems().values() if (x := system.library())]
        self.assertTrue(found)
        for driver in found:
            with self.subTest(driver.name):
                listed = driver.listed.read_text(encoding="utf-8").replace("\\\n", " ")
                lines = [x for x in listed.splitlines() if x and x[0] != "#"]
                for file in driver.besides:
                    self.assertTrue(file.address.startswith("https://"))
                    self.assertRegex(file.sha256, r"^[0-9a-f]{64}$")
                # What it is called after comes first.
                name = f"{driver.name}=={driver.version} "
                if driver.besides:
                    name = f"/{driver.name.lower()}-{driver.version}.jar"
                first = driver.besides[0].address if driver.besides else lines[0]
                self.assertIn(name, first)
                for line in lines:
                    package = (
                        r"^[A-Za-z0-9_.-]+==[0-9.]+(\s+--hash=sha256:[0-9a-f]{64})+$"
                    )
                    self.assertRegex(line, package)
                self.assertNotEqual(driver, replace(driver, version="0"))


if __name__ == "__main__":
    unittest.main()
