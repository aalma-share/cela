"""The id of a request, and the answer as it is kept and read back."""

import json
import unittest
from datetime import UTC, datetime

from base import request

NOW = datetime(2026, 12, 17, 10, 0, 5, tzinfo=UTC)


class AnId(unittest.TestCase):
    def test_it_begins_with_its_date_and_time_in_utc(self) -> None:
        there = datetime.fromisoformat("2026-12-17T12:00:05.900000+02:00")
        number = request.new_id(there)
        self.assertRegex(number, r"^r-20261217T100005-[0-9a-f]{8}$")
        self.assertEqual(request.id_time(number), NOW)

    def test_what_is_not_an_id_has_no_time(self) -> None:
        for text in (
            "",
            "note",
            "r-20261217T100005-7f3a9c1",
            "r-20261317T100005-7f3a9c1e",
            "r-20261217T100005-7f3a9c1e\n",
            "../r-20261217T100005-7f3a9c1e",
        ):
            with self.subTest(text):
                self.assertIsNone(request.id_time(text))


class AnAnswer(unittest.TestCase):
    def test_it_reads_back_as_it_was_made(self) -> None:
        for made in (
            request.Answer("r-1", "done", text="one\ntwo é"),
            request.Answer("r-1", "refused", "no connection has that name"),
        ):
            with self.subTest(made.outcome):
                data = request.answer_bytes(made)
                self.assertEqual(request.read_answer(data), made)

    def test_only_a_known_outcome_is_written(self) -> None:
        with self.assertRaises(ValueError):
            request.answer_bytes(request.Answer("r-1", "fine"))

    def test_half_an_emoji_does_not_damage_an_answer(self) -> None:
        made = request.Answer("r-1", "done", "x\ud83d", "a\udc00 \ud83d\ude00 é")
        came = request.read_answer(request.answer_bytes(made))
        self.assertEqual((came.why, came.text), ("x\ufffd", "a\ufffd \U0001f600 é"))

    def test_what_is_not_one_cannot_be_read(self) -> None:
        good = json.loads(request.answer_bytes(request.Answer("r-1", "done")))
        for change in (
            {"outcome": "fine"},
            {"outcome": ["done"]},
            {"id": 1},
            {"why": 1},
            {"text": []},
            {"more": 1},
            {"format": 2},
        ):
            data = json.dumps(good | change).encode()
            with self.subTest(change), self.assertRaises(request.UnreadableError):
                request.read_answer(data)


if __name__ == "__main__":
    unittest.main()
