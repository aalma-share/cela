"""A server runs only the commands on its list, and only as they are there."""

import json
import re
import shlex
import unittest
from pathlib import Path

from base.errors import RefusedError
from systems.linux import check, secret_names
from systems.linux.commands import COMMANDS, LEFT_OUT, Takes

SETTINGS = {
    "server": "server.example.com",
    "user": "reader",
    "key": r"C:\Users\owner\keys\server.key",
}
CASES = json.loads(Path(__file__).with_name("cases.json").read_text(encoding="utf-8"))
PLAIN = re.compile(r"[\w@%+=:,./~*?-]+")
# What a value of each kind that is looked into can be.
VALUES = {
    "AWK": "{print $1}",
    "SED": "1p",
    "LETTERS": "aux",
    "COLUMNS": "pid,cmd",
    "PORT": "443",
    "NUMBER": "3",
    "CLOCK": "08:00:00",
    "RADIX": "x",
    "+FORMAT": "+%F",
}


def asked(*args: str) -> dict:
    return {"args": list(args), "file": None}


def shown(text: str) -> str:
    """Returns on one line how a line was read."""
    said = ""
    for pipeline in check.pipelines(asked(text)):
        commands = []
        for command in pipeline.commands:
            words = [getattr(x, "text", x) for x in command.words]
            quoted = [x if PLAIN.fullmatch(x) else shlex.quote(x) for x in words]
            errors = [command.errors] if command.errors else []
            commands.append(" ".join([command.name, *quoted, *errors]))
        before = f"{' ' * (pipeline.after != ';')}{pipeline.after} " if said else ""
        said += before + " | ".join(commands)
    return said


def operands(takes: Takes, given: str) -> list[str]:
    """Returns one of each thing that a command takes without a dash.

    Args:
        given: what an option has already given, which is not taken twice.
    """
    kinds = [x.kind for x in takes.operands]
    if given in ("PATTERN", "SED") and given in kinds:
        kinds.remove(given)
    return [VALUES.get(kind, "one") for kind in kinds]


class EachCase(unittest.TestCase):
    def test_the_reads_are_let_through(self) -> None:
        for text in CASES["let_through"]:
            with self.subTest(text):
                self.assertEqual(check.check(asked(text), SETTINGS), "read")

    def test_the_rest_is_refused_saying_why(self) -> None:
        for text, why in CASES["refused"]:
            with self.subTest(text), self.assertRaises(RefusedError) as caught:
                check.check(asked(text), SETTINGS)
            self.assertRegex(
                str(caught.exception), "|".join(map(re.escape, why.split("|")))
            )

    def test_a_sign_in_one_of_several_words_says_how_to_write_it(self) -> None:
        for args in (["grep", "|", "/x"], ["ls", "$HOME"], ["ls", "cost$5.txt"]):
            with self.subTest(args), self.assertRaisesRegex(RefusedError, "goes whole"):
                check.check(asked(*args), SETTINGS)

    def test_a_name_with_signs_is_not_told_so(self) -> None:
        with self.assertRaises(RefusedError) as refused:
            check.check(asked("rm", "/x/*.txt"), SETTINGS)
        self.assertNotIn("goes whole", str(refused.exception))

    def test_every_command_takes_each_of_its_options(self) -> None:
        for name, takes in COMMANDS.items():
            needs = {x: takes.options[x] for x in takes.needs}
            for spelled, option in takes.options.items():
                given = {**needs, spelled: option}
                args = name.split()
                for each, one in given.items():
                    if one.name in needs and each == spelled and spelled not in needs:
                        continue
                    args.append("-3" if each == "-NUMBER" else each)
                    if one.takes and not one.may_go_alone:
                        args.append(VALUES.get(one.takes, "one"))
                own = operands(takes, option.takes)
                args = args if name == "find" else [*args, *own]
                with self.subTest(name, option=spelled):
                    self.assertEqual(check.check(asked(*args), SETTINGS), "read")

    def test_the_value_of_an_option_is_never_one_more_option(self) -> None:
        for name, takes in COMMANDS.items():
            for spelled, option in takes.options.items():
                self.assertTrue(spelled, name)
                if not option.takes or name == "find":
                    continue
                needs = [x for x in takes.needs if x != option.name]
                args = [*name.split(), spelled, "--zz"]
                for each in needs:
                    kind = takes.options[each].takes
                    args += [each, VALUES.get(kind, "one")] if kind else [each]
                args += operands(takes, option.takes)
                with self.subTest(name, option=spelled):
                    try:
                        [asks] = check.pipelines(asked(*args))
                    except RefusedError:
                        continue
                    words = [str(getattr(x, "text", x)) for x in asks.commands[0].words]
                    paths = [
                        x.text for x in asks.commands[0].words if hasattr(x, "text")
                    ]
                    # As a path it goes with a ./ before it.
                    self.assertTrue("--zz" in paths or "--zz" not in words)

    def test_what_was_left_out_is_not_on_it_and_says_why(self) -> None:
        for name, why in LEFT_OUT.items():
            with self.subTest(name):
                self.assertNotIn(name, COMMANDS)
                with self.assertRaises(RefusedError) as caught:
                    # An option may need that the command has what it runs with.
                    check.check(asked(*name.split()), SETTINGS)
                self.assertIn(why, str(caught.exception))

    def test_every_kind_that_is_looked_into_is_one_of_the_list(self) -> None:
        kinds = {
            kind
            for takes in COMMANDS.values()
            for kind in (
                *(x.kind for x in takes.operands),
                *(x.takes for x in takes.options.values()),
            )
        }
        self.assertLessEqual(check._CHECKS.keys() | {"FILE", "PATH"}, kinds)


class HowItIsRead(unittest.TestCase):
    def test_what_goes_is_what_was_read(self) -> None:
        for text, goes in (
            ("tail -n50 /x", "tail -n 50 /x"),
            ("ls -la /x -h", "ls -l -a -h /x"),
            ("grep -A3 x /y", "grep -A 3 x /y"),
            ("grep --regexp=x /y", "grep --regexp x /y"),
            ("journalctl -b -n 5", "journalctl -b -n5"),
            ("journalctl -n -u x", "journalctl -n -u x"),
            ("journalctl -S -1h", "journalctl -S-1h"),
            ("ps --sort -rss", "ps --sort=-rss"),
            ("ps -auxe", "ps -a --user xe"),
            ("ps -ef", "ps -A -f"),
            ("ps -ef -o pid,args", "ps -A -f --format pid,args"),
            ("ps -p 1 -o pid", "ps --pid 1 --format pid"),
            ("find /x -mtime -1", "find /x -mtime -1"),
            ("sar -uALL", "sar -u ALL"),
            ("journalctl -b -1", "journalctl -b-1"),
            ("lsof -i :80", "lsof -i:80"),
            ("nslookup -type ns x", "nslookup -type=ns x"),
            ("ls --color=never", "ls --color=never"),
            ("find /x -L", "find -L /x"),
            ("grep -- -x /y", "grep -- -x /y"),
            ("ls 'a b' 2>/dev/null | wc -l;ls", "ls 'a b' 2>/dev/null | wc -l; ls"),
        ):
            with self.subTest(text):
                self.assertEqual(shown(text), goes)

    def test_only_what_is_read_is_looked_at_on_the_server(self) -> None:
        for text, paths in (
            ("cat /a ~/b", ["/a", "~/b"]),
            ("ls /a", []),
            ("grep x /a /b", ["/a", "/b"]),
            ("grep -e x /a", ["/a"]),
            ("tar -tf /a", ["/a"]),
            ("sort - /a", ["/a"]),
            ("grep -r x", ["."]),
            ("grep x", []),
        ):
            with self.subTest(text):
                command = check.pipelines(asked(text))[0].commands[0]
                self.assertEqual([x.text for x in command.paths()], paths)

    def test_a_search_in_folders_leaves_out_what_holds_a_secret(self) -> None:
        for text in ("grep -r x /a", "egrep -rn x /a", "fgrep --recursive x /a"):
            with self.subTest(text):
                command = check.pipelines(asked(text))[0].commands[0]
                self.assertIn("--exclude=.[eE][nN][vV]", command.added)
                self.assertIn("--exclude-dir=.[sS][sS][hH]", command.added)
                self.assertTrue(command.searches)

    def test_sed_runs_in_its_own_mode_that_refuses_to_write(self) -> None:
        command = check.pipelines(asked("sed 'w /x' /y"))[0].commands[0]
        self.assertEqual(command.added, ["--sandbox"])


class TheNames(unittest.TestCase):
    def test_a_part_of_a_path_says_that_it_holds_a_secret(self) -> None:
        for path in (
            *(
                "/a/.env",
                "/a/.env.prod",
                "x.PEM",
                "a.pem.bak",
                "~/.ssh/config",
                "a.key",
            ),
            *("/etc/shadow", "/proc/1/environ", "~/airflow/airflow.cfg", "a/secrets/b"),
            *(
                "/etc/environment",
                ".bashrc",
                "~/.pgpass",
                "prod.env",
                "credentials.json",
            ),
        ):
            with self.subTest(path):
                self.assertIsNotNone(secret_names.secret_part(path))
        for path in (
            *("/var/log/syslog", "/etc/passwd", "~/app/load_passwords_table.py", "env"),
            *("/opt/airflow/dags/secrets_report.py", "environment.md", "keys.csv"),
            *("my.envoy.yaml", "app.environment.txt"),
        ):
            with self.subTest(path):
                self.assertIsNone(secret_names.secret_part(path))


class TheSettings(unittest.TestCase):
    def wrong(self, said: str, **other: str) -> None:
        with self.subTest(other), self.assertRaisesRegex(ValueError, said):
            check.check_settings({**SETTINGS, **other})

    def test_an_address_a_user_and_the_whole_path_of_a_key(self) -> None:
        for other in (
            {},
            {"server": "192.0.2.1:2222"},
            {"user": r"DOMAIN\reader"},
            {"key": "/home/owner/keys/server"},
            {"key": r"C:\My keys\server.pem"},
        ):
            with self.subTest(other):
                check.check_settings({**SETTINGS, **other})
        for server in (
            "-oProxyCommand=x",
            "a b",
            "a:b",
            "ssh://a",
            "a/",
            "reader@a",
            "",
        ):
            self.wrong("server is", server=server)
        for user in ("-x", "a b", "a;b", ""):
            self.wrong("user is", user=user)
        self.wrong("whole path", key="server.key")
        self.wrong("private one", key=r"C:\keys\server.pub")
        self.wrong("takes for something else", key=r"C:\%h\server.key")


if __name__ == "__main__":
    unittest.main()
