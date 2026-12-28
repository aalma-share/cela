"""How long the request that this process runs has left, for its type to go by.

What a type tells its server is a little less than the request has, so that it is the
server that stops, and says so.
"""

import time

# The most a request may have, for the tests of a type, which begin none.
_seconds, _began = 300.0, None
# What is left for the server to say that it stopped, and for the answer to come back.
_FOR_THE_ANSWER = 5
# When the time given to a server is over, once a type has asked for it.
_over: float | None = None


def begin(seconds: float) -> None:
    """Says how long the request has, from now on."""
    global _seconds, _began, _over
    _seconds, _began, _over = seconds, time.monotonic(), None


def left(less: float = _FOR_THE_ANSWER) -> int:
    """Returns how many seconds a type may give to what it asks for now.

    Args:
        less: how much of what is left is kept back.
    """
    global _over
    now = time.monotonic()
    seconds = max(1, int(_seconds - (now - _began if _began else 0) - less))
    _over = now + seconds
    return seconds


def is_over() -> bool:
    """Whether the time that a type gave to its server is over."""
    # Some count it from an instant before.
    return _over is not None and time.monotonic() >= _over - 0.25
