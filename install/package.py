"""Makes what a version is installed from: its zip, and the script that brings it.

    git add -A && python install/package.py

It takes what is staged, never what is not. In install/ it leaves the zip, and no other,
and writes its version and its fingerprint in get.ps1. It publishes nothing: that is the
commit of both, and its push. With an address after it, the version is for a trial from
there, such as http://127.0.0.1:8000.
"""

import hashlib
import io
import json
import re
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ADDRESS = "https://raw.githubusercontent.com/aalma-share/cela/main"
# What a machine needs. The tests, the design and the rest are only of the repository.
_INSTALLED = (
    *("base", "systems", "install.ps1", "README.md", "CHANGES.md"),
    *("docs/connections.md", "docs/what-may-run.md"),
)
# The oldest date that a zip can say, so that the same files give the same zip.
_WHEN = (1980, 1, 1, 0, 0, 0)


def main(address: str) -> None:
    """Writes the zip of what is staged, and what get.ps1 says of it."""
    tree = _git("write-tree").decode("ascii").strip()
    with tarfile.open(fileobj=io.BytesIO(_git("archive", tree, *_INSTALLED))) as tar:
        found = {x.name: tar.extractfile(x).read() for x in tar if x.isfile()}
    [version] = re.findall(rb'(?m)^VERSION = "(.+)"$', found["base/__init__.py"])
    version = version.decode("ascii")
    said = {"version": version, "files": _of_all(found), "address": address}
    found["published"] = json.dumps(said, indent=1).encode("ascii") + b"\n"

    name = f"cela-{version}"
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w", zipfile.ZIP_DEFLATED) as zipped:
        for path, data in sorted(found.items()):
            entry = zipfile.ZipInfo(f"{name}/{path}", _WHEN)
            entry.create_system = 3  # Else it says which system packaged it.
            zipped.writestr(entry, data, 8)
    fingerprint = hashlib.sha256(packed.getvalue()).hexdigest()

    folder = ROOT / "install"
    for older in folder.glob("cela-*.zip"):
        older.unlink()
    (folder / f"{name}.zip").write_bytes(packed.getvalue())
    script = (folder / "get.ps1").read_text(encoding="ascii")
    for word, value in (
        ("version", version),
        ("address", address),
        ("fingerprint", fingerprint),
    ):
        line = rf"(?m)^(    \${word} = )'.*'$"
        script, times = re.subn(line, rf"\1'{value}'", script)
        if times != 1:
            raise SystemExit(f"install/get.ps1 has no one line of ${word}")
    (folder / "get.ps1").write_bytes(script.encode("ascii"))
    print(f"Cela {version}, {len(packed.getvalue())} bytes, {fingerprint}")


def _of_all(found: dict[str, bytes]) -> str:
    """Returns one fingerprint of every file, by its path and what it has."""
    each = (
        f"{hashlib.sha256(data).hexdigest()} {path}\n"
        for path, data in sorted(found.items())
    )
    return hashlib.sha256("".join(each).encode("utf-8")).hexdigest()


def _git(*args: str) -> bytes:
    return subprocess.run(
        ["git", "-C", str(ROOT), *args], check=True, stdout=subprocess.PIPE
    ).stdout


if __name__ == "__main__":
    main(sys.argv[1].rstrip("/") if len(sys.argv) > 1 else ADDRESS)
