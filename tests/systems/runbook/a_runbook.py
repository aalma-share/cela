"""A runbook of a test: a script that says what it was given, with a file beside it."""

import json
import os
import sys
from pathlib import Path
from typing import Any

from systems.runbook.definition import load

SCRIPT = """import json, os, sys
from pathlib import Path

import beside

here = Path(__file__).resolve()
said = {
    "args": sys.argv[1:],
    "sql": Path("sql/orders.sql").read_text(encoding="utf-8"),
    "far": (here.parents[2] / "tools" / "far.txt").read_text(encoding="utf-8"),
    "there": sorted(x.name for x in here.parent.iterdir()),
    "cela": {k: v for k, v in os.environ.items() if k.startswith("CELA_")},
    "input": sys.stdin.read(),
    "beside": beside.NAME,
}
print(json.dumps(said))
print("the letters: ñ €")
"""
OPTIONS = """
[[option]]
name = "--feeds"
takes = "orders|returns"
most = 2

[[option]]
name = "--from-date"
takes = '\\d{4}-\\d{2}-\\d{2}'

[[option]]
name = "--dry-run"
"""
USES = {
    "server": "sql-example.database.windows.net",
    "database": "dw",
    "subscription": None,
    "signs_in_as": "reader@example.com",
}


def make(top: Path, script: str = SCRIPT, **more: Any) -> Path:
    """Writes a runbook as a repository has it, and returns its own file."""
    folder = top / "repo" / "automations" / "rebuild"
    (folder / "sql").mkdir(parents=True, exist_ok=True)
    (top / "repo" / "tools").mkdir(exist_ok=True)
    texts = {
        "rebuild.py": script,
        "beside.py": "NAME = 'beside'\n",
        "sql/orders.sql": "SELECT 1\n",
        "../../tools/far.txt": "far",
        # Nobody named it, so it is not there when it runs.
        "json.py": "raise SystemExit('planted')\n",
    }
    for name, text in texts.items():
        (folder / name).write_text(text, encoding="utf-8")
    says = {
        "run": [sys.executable, "rebuild.py"],
        "files": [name for name in texts if name != "json.py"],
        "seconds": 200,
    } | more
    lines = [f"{key} = {json.dumps(value)}\n" for key, value in says.items()]
    file = folder / "runbook.toml"
    file.write_text("".join(lines) + OPTIONS, encoding="utf-8")
    return file


def settings(file: Path, approved: bool = True) -> dict[str, Any]:
    """Returns the settings of a connection that runs it, with its other one's."""
    path = os.fspath(file)
    fingerprint = load(path).fingerprint if approved else None
    return {"file": path, "uses": USES, "approved": fingerprint}
