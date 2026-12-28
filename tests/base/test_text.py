"""What is shown in a terminal: nothing in it acts, and nothing in it hides."""

import io
import unittest

from base import text


class Safe(unittest.TestCase):
    def test_ordinary_text_stays_as_it_is(self) -> None:
        said = "Été 2026\té € 漢字 😀\nsecond line"
        self.assertEqual(text.safe(said), said)

    def test_what_acts_or_hides_is_shown_as_its_escape(self) -> None:
        for char, shown in {
            "\x1b": "\\u001b",
            "\r": "\\u000d",
            "\x9b": "\\u009b",
            "\u202e": "\\u202e",
            "\u200b": "\\u200b",
            "\ufe0f": "\\ufe0f",
            "\u3164": "\\u3164",
            "\U000e0041": "\\U000e0041",
        }.items():
            with self.subTest(shown):
                self.assertEqual(text.safe(f"a{char}b"), f"a{shown}b")

    def test_one_line_stays_one_line(self) -> None:
        self.assertEqual(text.one_line("a\nb\tc\r"), "a\\nb\\tc\\u000d")

    def test_what_a_stream_cannot_hold_is_escaped(self) -> None:
        data = io.BytesIO()
        stream = io.TextIOWrapper(data, encoding="cp1252", newline="\n")
        text.write("é 漢", stream)
        self.assertEqual(data.getvalue(), b"\xe9 \\u6f22\n")


if __name__ == "__main__":
    unittest.main()
