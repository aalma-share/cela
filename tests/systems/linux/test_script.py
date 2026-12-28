"""What the server's shell is given has nothing in it but what Cela wrote."""

import shlex
import unittest

from systems.linux import check
from systems.linux.script import quoted, script

# What each would do in a shell if it were not between quotes.
TRAPS = (
    "$(touch /tmp/x)",
    "`id`",
    "; id",
    "&& id",
    "| id",
    "> /tmp/x",
    "'; id; '",
    "'\\''",
    '"',
    "\\",
    "a\nid",
    "$HOME",
    "!!",
    "~",
    "{a,b}",
    "# x",
    "",
)


def written(*args: str) -> list[str]:
    """Returns the lines of the script from where the commands begin."""
    asked = check.pipelines({"args": list(args), "file": None})
    text = script(asked, "token0", 100).decode("utf-8")
    lines = text.splitlines()
    return lines[lines.index("ended=0") + 1 :]


class TheScript(unittest.TestCase):
    def test_every_word_comes_back_as_it_was(self) -> None:
        for trap in TRAPS:
            with self.subTest(trap):
                self.assertEqual(shlex.split(quoted(trap)), [trap])
                [line, *_] = "\n".join(written("echo", trap)).split("\nhow=")
                self.assertEqual(shlex.split(line), ["echo", trap])

    def test_of_a_path_only_the_home_and_the_signs_are_left_for_the_shell(self) -> None:
        for path, goes in (
            ("/var/log/*.log", "'/var/log/'*'.log'"),
            ("~/a b/c?", "\"$HOME\"'/a b/c'?"),
            ("~", '"$HOME"'),
            ("a", "./'a'"),
            ("-rf", "./'-rf'"),
            ("*", "./*"),
            ("../a", "'../a'"),
            ("", "''"),
            (".", "'.'"),
            ("/a[b]", "'/a'[b]"),
            ("/[!a-c]*", "'/'[!a-c]*"),
            ("/a;id", "'/a;id'"),
        ):
            with self.subTest(path):
                args = ["ls", "--", path] if path.startswith("-") else ["ls", path]
                self.assertEqual(
                    written(*args)[0].split(" ", 1)[1].removeprefix("'--' "), goes
                )

    def test_what_is_between_quotes_is_not_read_by_the_shell(self) -> None:
        for line, goes in (
            ("ls '/a*b?[c]'*", "ls '/a*b?[c]'*"),
            ("cat 'cost$5'", "cat ./'cost$5'"),
            ("ls '~/a'", "ls \"$HOME\"'/a'"),
            ("grep '~/a' /b", "grep '~/a' '/b'"),
            ("grep ~/a /b", "grep \"$HOME\"'/a' '/b'"),
            (
                "echo ~ ~/a/*.txt 'b*' c",
                "echo \"$HOME\" \"$HOME\"'/a/'*'.txt' 'b*' 'c'",
            ),
            ("dirname a/*", "dirname 'a/'*"),
            ("du -a --exclude ~/a ~", "du '-a' '--exclude' \"$HOME\"'/a' \"$HOME\""),
        ):
            with self.subTest(line):
                self.assertEqual(
                    [x for x in written(line) if not x.startswith("see")][0], goes
                )

    def test_where_find_looks_goes_as_its_tests_look_for_it(self) -> None:
        for line, goes in (
            ("find t -path 't/a*'", "find 't' '-path' 't/a*'"),
            ("find . -path './a'", "find '.' '-path' './a'"),
            ("find ~ -path '~/a'", "find \"$HOME\" '-path' \"$HOME\"'/a'"),
            ("find ./-a", "find './-a'"),
            ("find a ! -name b", "find 'a' '!' '-name' 'b'"),
        ):
            with self.subTest(line):
                self.assertEqual(written(line)[0], goes)

    def test_what_a_search_leaves_out_goes_after_what_the_agent_takes_in(self) -> None:
        [runs] = [x for x in written("grep -r x --include='*' -- /a") if "grep" in x]
        self.assertLess(runs.index("'--include' '*'"), runs.index("--exclude="))
        self.assertLess(runs.rindex("--exclude"), runs.index("'--' 'x' '/a'"))

    def test_two_folders_are_not_compared(self) -> None:
        see, files, *_ = written("diff /a - | diff /b /c")
        self.assertEqual(see, "see '/a' '/b' '/c'")
        self.assertEqual(files, "not_folders '/a' '/b' '/c'")

    def test_each_file_that_is_read_is_looked_at_before(self) -> None:
        see, runs, *_ = written("cat ~/a | grep x - /b/*")
        self.assertEqual(see, "see \"$HOME\"'/a' '/b/'*")
        self.assertEqual(runs, "cat \"$HOME\"'/a' | grep 'x' '-' '/b/'*")
        self.assertFalse(written("ls /a")[0].startswith("see"))

    def test_one_runs_or_not_by_how_the_one_before_ended(self) -> None:
        lines = written("ls /a && ls /b || ls /c; ls /d")
        tests = [x for x in lines if x.startswith("if")]
        self.assertEqual(
            tests, ["if [[ $ended == 0 ]]; then", "if [[ $ended != 0 ]]; then"]
        )
        self.assertEqual(lines.count("fi"), 2)

    def test_jq_has_no_environment_to_show(self) -> None:
        self.assertTrue(written("jq -n env")[0].startswith("env -i PATH="))

    def test_apt_keeps_nothing_of_what_it_reads(self) -> None:
        for line in ("apt list --installed", "apt-cache policy bash"):
            with self.subTest(line):
                for cache in ("pkgcache", "srcpkgcache"):
                    self.assertIn(f"Dir::Cache::{cache}=", written(line)[0])

    def test_nothing_is_cut_at_the_width_of_a_terminal(self) -> None:
        self.assertTrue(written("ps aux")[0].startswith("COLUMNS=100000 ps "))
        self.assertTrue(written("top -b -n 1")[0].startswith("COLUMNS=512 "))

    def test_what_it_brings_is_cut_on_the_server_and_its_end_is_told(self) -> None:
        self.assertEqual(
            written("ls /a")[-2:],
            [
                "} </dev/null | stdbuf -o0 head -c 100",
                "printf '%s\\n' \"$token all\" >&2",
            ],
        )

    def test_airflow_goes_with_the_request_only_when_it_is_asked_for(self) -> None:
        def whole(line: str) -> str:
            asked = check.pipelines({"args": [line], "file": None})
            return script(asked, "token0", 100).decode("utf-8")

        self.assertNotIn("reads=", whole("ls /a"))
        self.assertIn(
            "\nairflow why 'load_sales'\n", whole("airflow dags why load_sales")
        )
        self.assertIn(
            "\nairflow cli dags list-runs '-o' 'json' 'load_sales'\n",
            whole("airflow dags list-runs load_sales -o json"),
        )

    def test_it_names_no_program_nor_agent(self) -> None:
        asked = check.pipelines(
            {"args": ["airflow version; grep -r x /a"], "file": None}
        )
        text = script(asked, "token0", 100).decode("utf-8")
        before, _, reads = text.partition("reads='")
        reads, _, after = reads.partition("\n'\n")
        for part in (before, after):
            self.assertNotRegex(part.lower(), r"\bcela\b|claude|agent")


if __name__ == "__main__":
    unittest.main()
