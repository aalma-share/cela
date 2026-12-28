"""A long statement is looked at in an instant, whatever it is made of.

A pattern that is tried again from each letter of a long word takes hours with one of
1 MB, and nothing stops the check.
"""

import contextlib
import time
import unittest

from base.errors import RefusedError
from systems.db2 import check as db2
from systems.ibmi import check as ibmi
from systems.oracle import check as oracle
from systems.postgresql import check as postgresql
from systems.sqlserver import check as sqlserver

LONG = 100_000


class LongOnes(unittest.TestCase):
    def test_no_shape_takes_long(self) -> None:
        settings = {"database": "dw", "database_links": [], "linked_servers": []}
        blanks = "-- a line of an old script\n" * (LONG // 28)
        shapes = ("1" * LONG, "0x" + "AB" * (LONG // 2), "a" * LONG, "a." * LONG)
        shapes += (f'"{"a" * LONG}"', f"'{'1' * LONG}'", "@" * LONG)
        sent = [f"SELECT {shape}" for shape in shapes]
        sent += [f"{blanks}EXEC dbo.load_it 1", f"EXEC{' ' * LONG}load_it"]
        sent += [f"EXEC sp_who{' ' * LONG}!", f"SELECT 1 UPDATE{' ' * LONG}!"]
        sent += [
            f"SELECT E'a' {'-' * LONG}\nFROM t",
            f"SELECT E'{'a' * LONG}",
            "1/*" * LONG,
        ]
        for kind in (db2, ibmi, oracle, postgresql, sqlserver):
            for sql in sent:
                began = time.monotonic()
                with contextlib.suppress(RefusedError):
                    kind.check({"args": [], "file": sql}, settings)
                with self.subTest(kind.__name__, sql=sql[:12]):
                    self.assertLess(time.monotonic() - began, 5)


if __name__ == "__main__":
    unittest.main()
