"""Looks for names that must not be published in a folder that is about to be.

    python install/look_for_names.py <folder> <list>

The list is a file outside git with one regular expression on each line: a person, a
company, a server. An empty line or one that begins with # is passed over. It looks in
the path and the text of every file, in the files inside a zip, and, when the folder is
a repository, in who signed each commit, what it says and every line it changed. It says
where each one is, never the line that has it, and ends with 1 when there is any.
"""

import io
import re
import subprocess
import sys
import unicodedata
import zipfile
from collections.abc import Iterator
from pathlib import Path


def main(folder: Path, listed: Path) -> int:
    """Prints where the names of the list are, and returns how the program ends."""
    # An accent may be written as a letter of its own, here and in what is looked at.
    text = unicodedata.normalize("NFC", listed.read_text(encoding="utf-8-sig"))
    lines = [x.strip() for x in text.splitlines()]
    names = [re.compile(x, re.IGNORECASE) for x in lines if x and x[0] != "#"]
    places = list(_places(folder))
    if not names or not places:
        print("There is nothing to look for, or nowhere to look")
        return 1
    found = [
        f"{where}, line {number}"
        for where, text in places
        for number, line in enumerate([where, *text.splitlines()])
        if any(name.search(line) for name in names)
    ]
    print(*found, sep="\n", end="\n" if found else "")
    print(f"{len(names)} names, {len(places)} places, {len(found)} found")
    return 1 if found else 0


def _places(folder: Path) -> Iterator[tuple[str, str]]:
    """Gives every place there is to look in, by its name, with its text."""
    for path in sorted(folder.rglob("*")):
        inside = path.relative_to(folder)
        if path.is_file() and inside.parts[0] != ".git":
            yield from _texts(inside.as_posix(), path.read_bytes())
    if (folder / ".git").exists():
        # What a later commit took out is still public, so each change is looked at.
        told = "--format=%an%n%ae%n%cn%n%ce%n%B"
        asked = ["git", "-C", str(folder), "log", "--all", "-p", told]
        said = subprocess.run(asked, check=True, stdout=subprocess.PIPE).stdout
        yield "the commits", said.decode("utf-8", "replace")


def _texts(where: str, data: bytes) -> Iterator[tuple[str, str]]:
    if where.lower().endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(data)) as packed:
            for name in packed.namelist():
                yield from _texts(f"{where}: {name}", packed.read(name))
        return
    utf16 = data[:2] in (b"\xff\xfe", b"\xfe\xff")
    text = data.decode("utf-16" if utf16 else "utf-8", "replace")
    yield unicodedata.normalize("NFC", where), unicodedata.normalize("NFC", text)


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), Path(sys.argv[2])))
