"""Runs every test module, some at a time, each in a process of its own.

    python trials/suite.py [how many at a time]

It is `python -m unittest`, in less time. It ends with 1 when any of them fails, after
what that one said.
"""

import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main(at_a_time: int) -> int:
    """Runs them, says how it went, and returns how the program ends."""
    begun = time.monotonic()
    names = [
        ".".join(path.relative_to(ROOT).with_suffix("").parts)
        for path in sorted((ROOT / "tests").rglob("test_*.py"))
    ]
    with ThreadPoolExecutor(at_a_time) as pool:
        ended = list(pool.map(_run, names))
    ran = skipped = 0
    failed = []
    for name, run in zip(names, ended, strict=True):
        ran += _number(r"^Ran (\d+) test", run.stdout)
        skipped += _number(r"skipped=(\d+)", run.stdout)
        if run.returncode:
            failed.append(name)
            print(f"== {name}\n{run.stdout}")
    version = ".".join(map(str, sys.version_info[:3]))
    seconds = time.monotonic() - begun
    print(f"Python {version}: {ran} tests, {skipped} skipped, in {seconds:.0f} s")
    print(f"FAILED: {', '.join(failed)}" if failed else "every module passed")
    return 1 if failed else 0


def _run(name: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "unittest", name],
        cwd=ROOT,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        errors="replace",
    )


def _number(pattern: str, text: str) -> int:
    return sum(map(int, re.findall(pattern, text, re.MULTILINE)))


if __name__ == "__main__":
    sys.exit(main(int(sys.argv[1]) if len(sys.argv) > 1 else 6))
