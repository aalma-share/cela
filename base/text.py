"""Makes text from another system safe to show in a terminal."""

import unicodedata
from typing import TextIO

# An answer needs its tabs and its lines.
_KEEP = {"\t", "\n"}
# Controls, invisible format marks, surrogates, private use and unassigned characters:
# an escape sequence can repaint the screen or write the clipboard.
_UNSAFE_CATEGORIES = {"Cc", "Cf", "Cs", "Co", "Cn"}
# Characters of other categories that show as nothing or as a blank. With the variation
# selectors below, a value can carry text the owner does not see and the agent reads.
_UNSAFE_EXTRA = set(
    "\u180e\u2028\u2029\u034f\u17b4\u17b5\u115f\u1160\u3164\uffa0\u2800"
)
_UNSAFE_RANGES = (
    ("\ufe00", "\ufe0f"),
    ("\U000e0100", "\U000e01ef"),
    ("\u180b", "\u180f"),
)


def _is_unsafe(char: str) -> bool:
    if char in _KEEP:
        return False
    return (
        unicodedata.category(char) in _UNSAFE_CATEGORIES
        or char in _UNSAFE_EXTRA
        or any(first <= char <= last for first, last in _UNSAFE_RANGES)
    )


def _escape(char: str) -> str:
    code = ord(char)
    return f"\\u{code:04x}" if code <= 0xFFFF else f"\\U{code:08x}"


def safe(text: str) -> str:
    """Returns the text with every unsafe character replaced by its visible escape."""
    # Each different character is looked at once, since an answer can have millions.
    unsafe = {ord(char): _escape(char) for char in set(text) if _is_unsafe(char)}
    return text.translate(unsafe) if unsafe else text


def write(text: str, stream: TextIO) -> None:
    """Writes text and a line end, made safe, whatever the stream's encoding can hold.

    Windows gives a piped output a code page such as cp1252, and writing must not fail.
    """
    encoding = stream.encoding or "utf-8"
    shown = safe(text).encode(encoding, "backslashreplace").decode(encoding)
    stream.write(shown + "\n")
    # A window closed at once would lose what a piped stream still holds.
    stream.flush()


def one_line(text: str) -> str:
    """Returns the text with its line ends and tabs escaped, so it stays one line."""
    return safe(text).replace("\n", "\\n").replace("\t", "\\t")
