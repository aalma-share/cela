"""The tests, with a type of system of their own: `host`, which reaches nothing.

It has no environment, driver nor password, so what is common to every type is tried
with little. `stand_in_system` is what runs it.
"""

from pathlib import Path
from unittest import mock

import systems
from base import systems as types

_OWN = Path(__file__).with_name("type")

systems.__path__.append(str(_OWN))
with mock.patch.object(types, "FOLDER", _OWN):
    _found = types.systems.__wrapped__()
types.systems().update(_found)
