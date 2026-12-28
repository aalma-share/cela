"""Ends this command with the shell that ran it, where Windows would not.

Git Bash starts a program in a way that leaves it out of the shell's own tree. A harness
that cuts a command stops that tree, so the command would go on with nobody there.
"""

import ctypes
import os
import sys
import threading

# Where the launcher for Git Bash leaves the number of that shell.
ASKED_BY = "CELA_ASKED_BY"
_SYNCHRONIZE = 0x00100000
_FOR_EVER = 0xFFFFFFFF


def end_with_the_shell() -> None:
    """Has this process end as if it was killed once that shell is gone."""
    number = os.environ.pop(ASKED_BY, "")
    if sys.platform != "win32" or not number.isdigit():
        return
    windows = ctypes.WinDLL("kernel32")
    windows.OpenProcess.restype = ctypes.c_void_p
    shell = windows.OpenProcess(_SYNCHRONIZE, False, int(number))
    if not shell:
        return

    def wait() -> None:
        windows.WaitForSingleObject(ctypes.c_void_p(shell), _FOR_EVER)
        os._exit(1)

    threading.Thread(target=wait, daemon=True).start()
