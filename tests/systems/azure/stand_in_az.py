"""Takes the place of the Azure CLI: it answers what a file beside it says.

That file has, for the first words of a command, what to print, what to say on the error
output and its exit code. Each command is left in another, one line each. What a
command is to write in a file is in `files`, by the last part of its address.
"""

import json
import sys
from pathlib import Path


def main(folder: Path, args: list[str]) -> int:
    with open(folder / "asked", "a", encoding="utf-8") as asked:
        asked.write(json.dumps(args) + "\n")
    if "--output-file" in args:
        name = args[args.index("--url") + 1].partition("?")[0].rpartition("/")[2]
        if not (folder / "files" / name).exists():
            sys.stderr.write("ERROR: Not Found")
            return 1
        to = Path(args[args.index("--output-file") + 1])
        to.write_bytes((folder / "files" / name).read_bytes())
        return 0
    says = json.loads((folder / "says.json").read_text(encoding="utf-8"))
    for words, (text, said, code) in says.items():
        if args[: len(words.split())] == words.split():
            sys.stdout.buffer.write(text.encode("utf-8"))
            sys.stderr.buffer.write(said.encode("utf-8"))
            return code
    return 99


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), sys.argv[2:]))
