"""What the agent is told of the connections there are, and what it never is."""

import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

from base import drivers, listing
from base.config import Connection, Connections
from base.folders import Folders
from base.systems import systems

HERE = Folders(Path("nowhere"))
WEB = Connection(
    name="web-check",
    type="network",
    environment=None,
    purpose="work",
    about="Where the drivers come from",
    allow=(),
    paused=False,
    settings={"hosts": ["pypi.org", "*.example.com"]},
)
SITE = replace(WEB, name="site", about=None, purpose=None, paused=True)
BOTH = Connections({"web-check": WEB, "site": SITE}, {})


class TheList(unittest.TestCase):
    def test_it_tells_what_the_agent_needs_to_choose_and_to_ask(self) -> None:
        self.assertEqual(
            listing.listing(HERE, BOTH, ()),
            "web-check\n"
            "  system: Network check\n"
            "  purpose: work\n"
            "  what is in it: Where the drivers come from\n"
            "  hosts it may ask: pypi.org, *.example.com\n"
            "  may change: nothing\n"
            "  ask: cela ask web-check <host> [/path]. In a file, with --file, if"
            ' it has any of & | < > ^ % or "\n'
            "\n"
            "site\n"
            "  system: Network check\n"
            "  hosts it may ask: pypi.org, *.example.com\n"
            "  may change: nothing\n"
            "  cannot be used now: it is paused: only the owner resumes it, in the"
            " page\n"
            "  ask: cela ask site <host> [/path]. In a file, with --file, if"
            ' it has any of & | < > ^ % or "',
        )

    def test_it_keeps_those_that_match_every_word(self) -> None:
        for words, wanted in (
            (("web",), ["web-check"]),
            (("NETWORK",), ["web-check", "site"]),
            (("drivers", "work"), ["web-check"]),
            (("network", "site"), ["site"]),
            (("drivers come  Network",), ["web-check"]),
            # Where it goes is not what it is searched by.
            (("pypi.org",), []),
        ):
            with self.subTest(words):
                said = listing.listing(HERE, BOTH, words)
                found = [x for x in BOTH.found if f"{x}\n  system" in said]
                self.assertEqual(found, wanted)

    def test_nothing_that_matches_says_which_systems_there_are(self) -> None:
        said = listing.listing(HERE, BOTH, ("oracle",))
        wanted = "No connection matches. The systems there are: Network check."
        self.assertEqual(said, wanted)

    def test_a_file_with_a_mistake_is_named_so_it_is_not_taken_as_gone(self) -> None:
        broken = Connections({}, {"network.toml": "web is there twice"})
        for said in (
            listing.listing(HERE, broken, ()),
            listing.unknown(broken, "web"),
        ):
            self.assertIn("network.toml cannot be used until the owner corrects", said)
            # What the owner wrote there is not the agent's to read.
            self.assertNotIn("twice", said)
            self.assertNotIn("no connection yet", said)

    def test_a_setting_the_catalogue_does_not_list_is_never_told(self) -> None:
        network = systems()["network"]
        hidden = replace(network.fields[0], listed=False)
        types = {"network": replace(network, fields=(hidden,))}
        with mock.patch.object(listing, "systems", return_value=types):
            said = listing.listing(HERE, BOTH, ())
        self.assertNotIn("pypi.org", said)

    def test_of_azure_it_tells_the_subscription_and_not_the_login(self) -> None:
        own = "11111111-1111-1111-1111-111111111111"
        login = {"signs_in_as": "reader@example.com", "tenant": None}
        cloud = replace(
            WEB,
            name="cloud-dev",
            type="azure",
            environment="dev",
            settings={"subscription": own, **login},
        )
        said = listing.listing(HERE, Connections({"cloud-dev": cloud}, {}), ())
        self.assertIn(f"  subscription: {own}\n", said)
        self.assertIn("  environment: dev\n", said)
        self.assertNotIn("reader@example.com", said)
        self.assertNotIn("tenant", said)

    def test_one_with_no_environment_where_it_needs_one_cannot_be_used(self) -> None:
        types = {"network": replace(systems()["network"], environment=True)}
        with mock.patch.object(listing, "systems", return_value=types):
            self.assertIn("no environment", listing.unusable(HERE, WEB))
            self.assertIsNone(listing.unusable(HERE, replace(WEB, environment="dev")))
            self.assertIn("cannot be used now", listing.listing(HERE, BOTH, ()))

    def test_one_whose_driver_is_not_installed_cannot_be_used(self) -> None:
        login = {"user": "reader", "encryption": None, "linked_servers": ["SQL-SALES"]}
        settings = {"server": "sql.example.com", "database": "dw", **login}
        dw = replace(WEB, type="sqlserver", environment="dev", settings=settings)
        self.assertIn("is not installed", listing.unusable(HERE, dw))
        said = listing.listing(HERE, Connections({"dw-dev": dw}, {}), ())
        self.assertIn("  linked servers it may read: SQL-SALES\n", said)
        self.assertIn("  database: dw\n", said)
        for hidden in ("reader", "sql.example.com"):
            self.assertNotIn(hidden, said)
        with mock.patch.object(drivers.Driver, "is_installed", return_value=True):
            self.assertIsNone(listing.unusable(HERE, dw))


class AnUnknownName(unittest.TestCase):
    def test_the_ones_that_look_like_it_are_given(self) -> None:
        for name in ("web-chek", "WEB-CHECK", "web", "webcheck"):
            with self.subTest(name):
                said = listing.unknown(BOTH, name)
                self.assertIn("these look like it: web-check", said)
        said = listing.unknown(BOTH, "dw-prod")
        wanted = "no connection is called dw-prod; cela list says which there are"
        self.assertEqual(said, wanted)


if __name__ == "__main__":
    unittest.main()
