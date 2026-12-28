"""`python -m base <command>`: what the launcher `cela` runs."""

import sys

from base.command.cli import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
