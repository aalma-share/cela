"""What a read brought fits in an answer, and says when there was more."""

import datetime
import json
import unittest
from decimal import Decimal
from unittest import mock

from systems.sql import answer
from systems.sql.answer import MOST_ROWS, brought, joined

# As if an answer had room for less, so that filling it takes no time.
ROOM = 1024 * 1024


class Answers(unittest.TestCase):
    def setUp(self) -> None:
        self.enterContext(mock.patch.object(answer, "MAX_BYTES", ROOM - 64 * 1024))

    def test_no_more_rows_come_than_were_asked_for_and_it_says_so(self) -> None:
        rows = iter([(number,) for number in range(10)])
        outcome = brought([(["n"], rows)], 3)
        self.assertEqual(outcome.text, "n\n---\n0\n1\n2")
        self.assertEqual(outcome.rows, 3)
        self.assertIn("only the first 3 rows", outcome.why)
        self.assertIsNone(brought([(["n"], [(1,), (2,)])], 2).why)
        # At the most there is, asking for more would only be refused.
        rows = [(number,) for number in range(MOST_ROWS + 1)]
        outcome = brought([(["n"], rows)], MOST_ROWS)
        self.assertEqual(outcome.rows, MOST_ROWS)
        self.assertIn("the most that come: filter, count or group", outcome.why)
        self.assertNotIn("--rows", outcome.why)

    def test_a_row_that_does_not_fit_stays_out_whole(self) -> None:
        wide = "é" * 10_000
        outcome = brought([(["n", "t"], [(n, wide) for n in range(100)])], 100)
        self.assertIn(f"only the first {outcome.rows} rows", outcome.why)
        lines = outcome.text.split("\n")
        self.assertEqual(len(lines), 2 + outcome.rows)
        self.assertTrue(lines[-1].endswith(wide))
        self.assertLess(len(json.dumps(outcome.text)), ROOM)

    def test_of_a_first_row_that_does_not_fit_its_beginning_comes(self) -> None:
        outcome = brought([(["t"], [("é" * 900_000,), ("x",)])], 9)
        self.assertIn("only the beginning of one row", outcome.why)
        self.assertGreater(len(outcome.text), 80_000)
        self.assertLess(len(json.dumps(outcome.text)), ROOM)
        self.assertEqual(outcome.rows, 1)

    def test_columns_that_do_not_fit_by_themselves_are_not_cut(self) -> None:
        wide = ["é" * 1000] * 200
        outcome = brought([(wide, [(1,) * 200])], 9)
        self.assertEqual((outcome.outcome, outcome.text), ("failed", None))
        self.assertIn("ask for fewer", outcome.why)
        outcome = brought([(["n"], [(1,)]), (wide, [])], 9)
        self.assertEqual((outcome.outcome, outcome.text), ("done", "n\n---\n1"))
        # With room for the columns alone, the row is cut to nothing and it ends.
        for spare in range(0, 40):
            wide = ["x" * ((1024 - 64) * 1024 - spare)]
            brought([(wide, [("y" * 100,)])], 9)

    def test_each_value_is_read_as_the_database_shows_it(self) -> None:
        row = (Decimal("0E-4"), True, b"\x01\xff", datetime.date(2026, 1, 2), "a\tb\\")
        outcome = brought([(list("abcde"), [row, row])], 9)
        self.assertIn("0.0000 | 1 | 0x01ff | 2026-01-02 | a\\tb\\\\", outcome.text)

    def test_one_value_alone_goes_as_it_is(self) -> None:
        self.assertEqual(
            brought([(["code"], [("a\n|b",)])], 9).text, "code\n---\na\n|b"
        )
        self.assertEqual(brought([(["code"], [(None,)])], 9).text, "code\n---\nNULL")

    def test_a_text_by_pieces_is_one_up_to_what_fits(self) -> None:
        self.assertEqual(joined(["a\n", None, "b"]).text, "a\nb")
        outcome = joined(["x" * 100_000] * 20)
        self.assertIn("only its beginning", outcome.why)
        self.assertLess(len(outcome.text), ROOM)

    def test_with_no_rows_it_still_says_the_columns(self) -> None:
        outcome = brought([(["a", "b"], [])], 9)
        self.assertEqual((outcome.text, outcome.rows), ("a | b\n---", 0))


if __name__ == "__main__":
    unittest.main()
