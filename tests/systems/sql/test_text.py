"""A statement is read as its database reads it: what is a text, and what is code."""

import unittest

from systems.sql.text import UnclosedError, as_written, blank, one_word, without_end


def read(sql: str, **more: object) -> str:
    said = {"brackets": True, "nested": True} | more
    return " ".join(blank(sql, **said).split())


class Blank(unittest.TestCase):
    def test_texts_comments_and_quoted_names_go_out(self) -> None:
        self.assertEqual(
            read("SELECT 'a; DROP' /* x */ AS [b] -- y\nFROM t"), "SELECT AS FROM t"
        )
        self.assertEqual(read("SELECT 'it''s' x"), "SELECT x")
        self.assertEqual(read('SELECT "a""b" x'), "SELECT x")

    def test_a_bracket_is_a_quote_only_where_it_is(self) -> None:
        self.assertEqual(read("SELECT a[1]", brackets=False), "SELECT a[1]")
        self.assertEqual(read("SELECT [a]]b] x"), "SELECT x")

    def test_a_comment_inside_another_is_read_as_the_database_does(self) -> None:
        self.assertEqual(read("/* /* */ x */ SELECT 1"), "SELECT 1")
        with self.assertRaises(UnclosedError):
            read("/* /* */ x", nested=False)

    def test_what_does_not_end_is_not_guessed(self) -> None:
        for sql in ("SELECT 'x", "SELECT [x", 'SELECT "x', "/* x", "/* /* */"):
            with self.subTest(sql), self.assertRaises(UnclosedError):
                read(sql)

    def test_a_quoted_name_is_one_word_when_it_is_asked_for(self) -> None:
        one = read("[a.b].[c d].t", names=one_word)
        self.assertEqual(len(one.split(".")), 3)
        self.assertEqual(as_written(one), "a.b . c d .t")
        self.assertNotEqual(one_word("a-b"), one_word("a_b"))
        self.assertEqual(read("[a.b].t", names=str), "a.b .t")


class Comments(unittest.TestCase):
    def test_they_go_and_what_is_quoted_stays(self) -> None:
        for given, left in (
            (
                "SELECT 'a--b', \"c/*\" -- one\nFROM t",
                "SELECT 'a--b', \"c/*\"  \nFROM t",
            ),
            ("SELECT/* a /* b */ c */1", "SELECT 1"),
            ("SELECT 'it''s' --(*VENDOR(X) , 2 *)--", "SELECT 'it''s'  "),
        ):
            with self.subTest(given):
                came = blank(given, brackets=False, nested=True, only_comments=True)
                self.assertEqual(came, left)


class TheEnd(unittest.TestCase):
    def test_what_a_script_has_after_a_statement_goes(self) -> None:
        for given, left in (
            ("SELECT 1; -- done", "SELECT 1"),
            ("SELECT 1\r\n/\r\n", "SELECT 1"),
            ("SELECT 1 -- one\n;\n/* and */\n/", "SELECT 1"),
            ("SELECT ';--'", "SELECT ';--'"),
            ("SELECT 4 / 2", "SELECT 4 / 2"),
            ("SELECT 1; SELECT 2;", "SELECT 1; SELECT 2"),
            ("SELECT 'it''s -- \n/'", "SELECT 'it''s -- \n/'"),
            (" ;\n", ""),
            ("SELECT 1\n  /  \n", "SELECT 1"),
            ("SELECT 4\n / 2", "SELECT 4\n / 2"),
            ("SELECT 1 -- as it is\n", "SELECT 1 -- as it is\n"),
        ):
            with self.subTest(given):
                self.assertEqual(without_end(given), left)


if __name__ == "__main__":
    unittest.main()
