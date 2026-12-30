"""What a server brought comes back with how it went, and nothing half is whole."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from base.systems import Outcome
from systems.linux import run, ssh
from tests.systems.linux import stand_in_ssh

ALL = "{token} all\n"
WELL = "{token} ended 0 0\n" + ALL


class WithAStandIn(unittest.TestCase):
    """With an ssh that says what each test needs, and reaches nothing."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.here = Path(tmp.name)
        key = self.here / "server key"
        key.write_text("invented", encoding="utf-8")
        self.settings = {"server": "192.0.2.1", "user": "reader", "key": str(key)}
        command = [sys.executable, stand_in_ssh.__file__, str(self.here)]
        # The list that subprocess takes begins with the program alone.
        real = ssh.subprocess.run

        def started(args: list[str], **other: object) -> object:
            return real([*command, *args[1:]], **other)

        self.enterContext(mock.patch.object(ssh.subprocess, "run", started))
        self.enterContext(mock.patch.object(ssh, "program", lambda: "ssh"))

    def says(
        self, text: str = "", said: str = WELL, status: int = 0, before: str = ""
    ) -> None:
        says = {"text": text, "said": said, "status": status, "before": before}
        (self.here / "says.json").write_text(json.dumps(says), encoding="utf-8")

    def ask(self, line: str = "ls /x") -> Outcome:
        return run.run({"args": [line], "file": None}, self.settings, "read")


class WhatComesBack(WithAStandIn):
    def test_what_it_brought_and_what_ran(self) -> None:
        self.says("a\né\n")
        ended = self.ask("ls -la /x")
        self.assertEqual(
            (ended.outcome, ended.why, ended.text), ("done", None, "a\né\n")
        )
        self.assertEqual(ended.ran[0]["exit"], 0)

    def test_what_is_written_down_is_what_this_machine_ran(self) -> None:
        self.says("a\n")
        lines = self.ask("ls -la '/x y'; airflow dags why a_dag").ran[0]["command"]
        began, *_, runs, ended = lines.splitlines()
        started = json.loads((self.here / "asked.json").read_text(encoding="utf-8"))
        whole = subprocess.list2cmdline(["ssh", *started])
        self.assertEqual((began, ended), (f"{whole} <<'EOF'", "EOF"))
        self.assertEqual(runs, "ls '-l' '-a' '/x y'; airflow why 'a_dag'")
        self.assertIn("a program of Cela's own", lines)
        # Each of them is in what the server was given.
        given = (self.here / "script").read_text(encoding="utf-8").splitlines()
        self.assertLessEqual(set(runs.split("; ")), set(given))
        alone = self.ask("ls /x").ran[0]["command"]
        self.assertNotIn("a program of Cela's own", alone)

    def test_nothing_is_said_to_be_nothing(self) -> None:
        self.says("", "{token} ended 0 1\n" + ALL)
        ended = self.ask("grep x /y")
        self.assertEqual(ended.outcome, "done")
        self.assertEqual(ended.why, "it brought nothing; grep ended with 1")

    def test_what_went_wrong_is_said_with_what_the_command_said(self) -> None:
        self.says("", "ls: cannot open '/x'\n{token} ended 0 2\n" + ALL)
        ended = self.ask()
        self.assertEqual(ended.outcome, "failed")
        self.assertEqual(ended.why, "ls ended with 2, and said: ls: cannot open '/x'")

    def test_what_a_part_brought_comes_with_what_went_wrong_in_another(self) -> None:
        self.says("a\n", "no\n{token} ended 0 2 0\n{token} ended 1 0\n" + ALL)
        ended = self.ask("ls /x | head; ls /y")
        self.assertEqual((ended.outcome, ended.text), ("done", "a\n"))
        self.assertEqual(ended.why, "ls ended with 2, and said: no")

    def test_the_one_that_a_head_closed_did_not_go_wrong(self) -> None:
        self.says("a\n", "{token} ended 0 141 0\n" + ALL)
        self.assertIsNone(self.ask("cat /x | head -1").why)

    def test_what_a_command_says_besides_is_told_though_it_went_well(self) -> None:
        said = "a greeting\n{token} began\nyou do not see all\n{token} ended 0 0\n"
        self.says("a\n", said + ALL)
        ended = self.ask("journalctl -n 5")
        self.assertEqual(
            (ended.outcome, ended.why, ended.text),
            ("done", "you do not see all", "a\n"),
        )

    def test_a_search_says_that_it_left_files_out(self) -> None:
        self.says("", "{token} ended 0 1\n" + ALL)
        why = self.ask("grep -r x /y").why
        self.assertTrue(why.startswith("it brought nothing"), why)
        self.assertIn("a search leaves out the files", why)

    def test_what_the_account_prints_by_itself_is_not_the_answer(self) -> None:
        self.says("a\n", before="Welcome\n")
        self.assertEqual(self.ask().text, "a\n")

    def test_a_number_that_may_be_an_error_is_said_when_its_errors_are_not(
        self,
    ) -> None:
        self.says("up\n", "{token} ended 0 0\n{token} ended 1 1\n" + ALL)
        why = self.ask("uptime -s; journalctl -S nonsense 2>/dev/null").why
        self.assertEqual(why, "journalctl ended with 1")
        self.says("", "{token} ended 0 1\n{token} ended 1 1\n" + ALL)
        why = self.ask("journalctl -S nonsense 2>/dev/null; cat /nope").why
        self.assertEqual(why, "journalctl ended with 1; cat ended with 1")
        self.says("", "{token} ended 0 1\n" + ALL)
        alone = self.ask("lsof -i :80 2>/dev/null")
        self.assertEqual(alone.outcome, "done")
        self.assertEqual(alone.why, "it brought nothing; lsof ended with 1")
        self.says("up\n", "{token} ended 0 0\n{token} ended 1 1\n" + ALL)
        self.assertIsNone(self.ask("uptime -s; grep x /y 2>/dev/null").why)

    def test_a_command_that_is_not_there_is_said_so(self) -> None:
        self.says(
            "", "bash: line 9: jq: command not found\n{token} ended 0 127\n" + ALL
        )
        why = self.ask("jq . /x").why
        self.assertIn("jq is not on that server", why)
        self.assertNotIn("line 9", why)

    def test_a_long_answer_is_cut_and_says_so(self) -> None:
        self.says("x" * (ssh.MOST_BYTES + 1), "{token} ended 0 141\n" + ALL)
        ended = self.ask("cat /x")
        self.assertEqual(len(ended.text), ssh.MOST_BYTES)
        self.assertIn("only the first 51,200 bytes", ended.why)

    def test_a_file_that_the_server_did_not_read_is_a_refusal(self) -> None:
        for said, why in (
            ("secret /a/.env", "by the name of .env"),
            ("secret /a/link", "/a/link leads to what may hold a secret"),
            ("kind /a b", "/a b is not a file, but a device"),
            ("folder /a", "/a is a folder"),
        ):
            self.says("", "{token} no " + said + "\n" + ALL)
            with self.subTest(said):
                ended = self.ask("cat /a/*")
                self.assertEqual((ended.outcome, ended.text), ("refused", None))
                self.assertIn(why, ended.why)


class WhatIsNotWhole(WithAStandIn):
    def test_one_that_took_too_long(self) -> None:
        for status in (124, 137):
            for said in ("", "{token} ended 0 0\n"):
                self.says("a\n", said, status)
                with self.subTest(status, said=said):
                    ended = self.ask("ls /x; ls /y")
                    self.assertEqual(ended.text, "a\n")
                    self.assertIn("did not end in 285 seconds", ended.why)
                    self.assertNotIn("connection was lost", ended.why)
                    # It is how ssh ended, and not a command of the server.
                    self.assertEqual(ended.ran[0]["exit"], status)

    def test_a_connection_lost_halfway(self) -> None:
        self.says("a\n", "{token} ended 0 0\nTimeout, server not responding.\n", 255)
        ended = self.ask("ls /x; ls /y")
        self.assertEqual(ended.text, "a\n")
        self.assertIn("the connection was lost before it ended", ended.why)
        self.assertEqual(ended.ran[0]["exit"], 255)

    def test_a_connection_lost_in_the_first_command(self) -> None:
        self.says("a\n", "{token} began\nTimeout, server not responding.\n", 255)
        ended = self.ask("ls /x")
        self.assertEqual(ended.text, "a\n")
        self.assertIn("the connection was lost before it ended", ended.why)


class HowItIsReached(WithAStandIn):
    def asked(self) -> list[str]:
        return json.loads((self.here / "asked.json").read_text(encoding="utf-8"))

    def test_with_one_key_and_only_to_a_server_that_is_known(self) -> None:
        self.says("a\n")
        self.ask()
        asked = self.asked()
        for option in (
            *("BatchMode=yes", "IdentitiesOnly=yes", "IdentityAgent=none"),
            *("StrictHostKeyChecking=yes", "ClearAllForwardings=yes"),
        ):
            self.assertIn(option, asked)
        self.assertEqual(asked[:2], ["-F", "none"])
        self.assertEqual(asked[asked.index("-i") + 1], self.settings["key"])
        self.assertEqual(asked[asked.index("-p") + 1], "22")
        self.assertEqual(asked[-3:-1], ["--", "192.0.2.1"])
        # What was asked goes by the standard input, and is in no list of processes.
        self.assertNotIn("/x", asked[-1])

    def test_by_another_port(self) -> None:
        self.says("a\n")
        self.settings["server"] = "192.0.2.1:2222"
        self.ask()
        self.assertEqual(self.asked()[self.asked().index("-p") + 1], "2222")
        self.says("", "No ED25519 host key is known for [192.0.2.1]:2222", 255)
        self.assertIn('ssh -p 2222 -i "', self.ask().why)
        self.says("", "WARNING: REMOTE HOST IDENTIFICATION HAS CHANGED!", 255)
        self.assertIn('ssh-keygen -R "[192.0.2.1]:2222" on', self.ask().why)

    def test_why_it_was_not_reached_and_what_the_owner_does(self) -> None:
        for said, why in (
            ("No ED25519 host key is known for 192.0.2.1", "does not know that server"),
            (
                "WARNING: REMOTE HOST IDENTIFICATION HAS CHANGED!",
                "ssh-keygen -R 192.0.2.1 on",
            ),
            (
                "WARNING: UNPROTECTED PRIVATE KEY FILE!\nPermission denied",
                "other accounts",
            ),
            (
                "reader@192.0.2.1: Permission denied (publickey).",
                "does not take that key",
            ),
            (
                "connect to host 192.0.2.1 port 22: refused",
                "ended with 255: connect to",
            ),
            ("", "did not say why. It may be that nobody answers at 192.0.2.1"),
        ):
            self.says("", said, 255)
            with self.subTest(said):
                ended = self.ask()
                self.assertEqual((ended.outcome, ended.text), ("failed", None))
                self.assertIn(why, ended.why)
                [ran] = ended.ran
                self.assertTrue(ran["command"].startswith("ssh -F none"))
                self.assertEqual(ran["exit"], 255)

    def test_with_no_key_nothing_is_started(self) -> None:
        self.settings["key"] = str(self.here / "other")
        ended = self.ask()
        self.assertIn("there is no file", ended.why)
        self.assertEqual(ended.ran, [])
        self.assertFalse((self.here / "asked.json").exists())


class TheProgram(unittest.TestCase):
    def test_on_windows_it_is_the_one_of_windows(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            own = Path(folder) / "System32" / "OpenSSH" / "ssh.exe"
            own.parent.mkdir(parents=True)
            own.touch()
            with (
                mock.patch.object(ssh.sys, "platform", "win32"),
                mock.patch.dict(ssh.os.environ, {"SYSTEMROOT": folder}),
            ):
                self.assertEqual(ssh.program(), str(own))


class TheTest(WithAStandIn):
    FOUND = 'reader\nserver\nPRETTY_NAME="Debian GNU/Linux 12 (bookworm)"\nup 3 days\n'
    ENDED = "".join(f"{{token}} ended {x} 0\n" for x in range(4))

    def test_it_says_who_signs_in_and_where(self) -> None:
        self.says(self.FOUND, self.ENDED + ALL)
        self.assertEqual(
            run.test(self.settings).text.splitlines(),
            [
                "Signed in as reader",
                "server, with Debian GNU/Linux 12 (bookworm), up 3 days",
            ],
        )

    def test_a_server_that_lacks_some_of_it_is_as_good(self) -> None:
        ended = "{token} ended 0 0\n{token} ended 1 127\n{token} ended 2 2\n"
        self.says("reader\nup 3 days\n", ended + "{token} ended 3 0\n" + ALL)
        said = run.test(self.settings)
        self.assertEqual(said.outcome, "done")
        self.assertEqual(said.text.splitlines(), ["Signed in as reader", "up 3 days"])

    def test_what_a_server_does_not_say_is_not_left_open(self) -> None:
        ended = "".join(f"{{token}} ended {at} 1\n" for at in range(4))
        self.says("", ended + ALL)
        self.assertEqual(run.test(self.settings).text, "Signed in")

    def test_one_whose_connection_is_lost_failed(self) -> None:
        self.says("reader\n", "{token} ended 0 0\n", 255)
        ended = run.test(self.settings)
        self.assertEqual((ended.outcome, ended.text), ("failed", None))
        self.assertIn("connection was lost", ended.why)
        self.assertEqual(ended.ran[0]["exit"], 255)

    def test_one_that_is_not_reached_failed(self) -> None:
        self.says("", "No ED25519 host key is known for 192.0.2.1", 255)
        self.assertEqual(run.test(self.settings).outcome, "failed")


if __name__ == "__main__":
    unittest.main()
