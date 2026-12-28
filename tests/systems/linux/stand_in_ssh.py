"""Takes the place of ssh: it answers what a file says, and reaches nothing.

That file has the status to end with, and the texts to print. In them {token} is the
word that the script it was given begins its own lines with. What it was started with,
and the script, are left beside it.
"""

import json
import re
import sys
from pathlib import Path


def main(folder: Path, args: list[str]) -> int:
    script = sys.stdin.buffer.read().decode("utf-8")
    (folder / "asked.json").write_text(json.dumps(args), encoding="utf-8")
    (folder / "script").write_text(script, encoding="utf-8")
    says = json.loads((folder / "says.json").read_text(encoding="utf-8"))
    token = re.match(r"token='(\w+)'", script)[1]
    # The server's own shell may say something before the script does.
    text = f"{says['before']}{token} began\n{says['text']}"
    sys.stdout.buffer.write(text.encode("utf-8"))
    sys.stderr.buffer.write(says["said"].replace("{token}", token).encode("utf-8"))
    return says["status"]


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), sys.argv[2:]))
