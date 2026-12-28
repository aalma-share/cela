"""A line is read as a shell would, and what is not read is refused."""

import shlex
import unittest

from base.errors import RefusedError
from systems.linux import line


def words(*args: str) -> list[list[list[str]]]:
    return [[stage.words for stage in one.stages] for one in line.read(list(args))]


class ALine(unittest.TestCase):
    def test_its_words_are_the_ones_a_shell_finds(self) -> None:
        for text in (
            "ls -la /var/log",
            "a  'b c'\t\"d e\" f\\ g",
            "a 'b'\"c\"d",
            r"""a "b\"c\\d\e" 'f\g' h\'i""",
            "a '' \"\"",
            "a 'b\nc'",
            "a ~/b *.log c?",
            "a=b --c=d",
        ):
            with self.subTest(text):
                self.assertEqual(words(text), [[shlex.split(text)]])

    def test_what_joins_one_command_to_another(self) -> None:
        read = line.read(["a | b 2>/dev/null && c 2>&1 | d || e; f\ng"])
        self.assertEqual([x.after for x in read], [";", "&&", "||", ";", ";"])
        self.assertEqual([len(x.stages) for x in read], [2, 2, 1, 1, 1])
        self.assertEqual(read[0].stages[1].errors, line.NOWHERE)
        self.assertEqual(read[1].stages[0].errors, line.TOGETHER)
        self.assertEqual(read[2].stages[0].errors, "")

    def test_a_long_one_goes_on_in_the_next(self) -> None:
        self.assertEqual(words("a \\\n b \\\n| c"), [[["a", "b"], ["c"]]])
        self.assertEqual(words("a\r\nb"), [[["a"]], [["b"]]])

        self.assertEqual(words("a |\n\nb"), [[["a"], ["b"]]])
        self.assertEqual(
            [x.after for x in line.read(["a &&\nb ||\n c"])][1:], ["&&", "||"]
        )

    def test_a_comment_is_not_read(self) -> None:
        self.assertEqual(words("# x | y\na b#c # d 'e\nf"), [[["a", "b#c"]], [["f"]]])
        self.assertEqual(words("a '# b' \\# c"), [[["a", "# b", "#", "c"]]])

    def test_a_word_knows_what_was_between_quotes(self) -> None:
        for text, pieces in (
            ("a*'b*'?", [("a", False), ("*", True), ("b*", False), ("?", True)]),
            ("\\*[a-c][d", [("*", False), ("[a-c]", True), ("[d", False)]),
            ("'[a]'", [("[a]", False)]),
        ):
            with self.subTest(text):
                [[[word]]] = words(text)
                self.assertEqual([x for x in word.pieces() if x[0]], pieces)
        word = line.Word("ab*c*", {2})
        self.assertEqual([*word.after(1).pieces()][1], ("*", True))
        self.assertEqual([*word.after(3).pieces()], [("c*", False)])

    def test_a_number_before_a_sign_is_not_an_error_output(self) -> None:
        for text in ("a 12>/dev/null", "a2>/dev/null", "a 2>/dev/nullx", "a 2>&12"):
            with self.subTest(text), self.assertRaises(RefusedError):
                line.read([text])

    def test_the_words_that_come_apart_are_left_as_they_are(self) -> None:
        # The shell has already taken the quotes off.
        self.assertEqual(
            words("a", "b c", "$d", "|", "e"), [[["a", "b c", "$d"], ["e"]]]
        )
        self.assertEqual(words("a", ">", "b"), [[["a", ">", "b"]]])

    def test_a_dollar_of_a_text_is_read_where_nothing_takes_its_place(self) -> None:
        self.assertEqual(words("a 'x$y' \"x$\" x$"), [[["a", "x$y", "x$", "x$"]]])
        for text in ("a $b", 'a "$b"', "a ${b}", "a $(b)", "a $'b'", "a $1", "a $$"):
            with self.subTest(text), self.assertRaises(RefusedError):
                line.read([text])


if __name__ == "__main__":
    unittest.main()
