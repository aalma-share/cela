# Cela

An AI agent is useful on the machine that reaches a company's systems, but it must not see a password nor change anything that nobody allowed. **Cela is the one command by which it asks**: it decides, runs what is
allowed, writes it down and prints the answer. It works from any program that can run a command, and is installed with one line.

What each document is for:

| Read | For |
|---|---|
| [docs/design.md](docs/design.md) | What Cela is, what it must do and never do, how it works, and the milestones |
| [docs/code.md](docs/code.md) | The map of the code, its patterns, and how each list of commands was reviewed |
| [docs/what-may-run.md](docs/what-may-run.md) | What each type of system lets through, and why |
| [docs/connections.md](docs/connections.md) | How each type is reached: its driver, its sign-in, its encryption |
| [docs/decisions.md](docs/decisions.md) | The choices that would be costly to undo, with their reasons |
| [docs/backlog.md](docs/backlog.md) | What waits, and what is still to be proven on a real system |

Two things are only of the machine where Cela is developed, and git ignores them: `CLAUDE.local.md`, with what an agent has to know of that machine, and the folder `private/`. If one is missing, ask; never search the disk for it. `private/` has:

- `names.txt`: the names that must never be published, one regular expression on each line, for step 4 of publishing.
- `test-machine.toml`: how the Windows test machine is reached. `options` are those of `ssh`; `[tests]` has `at`, its account, `run`, what runs a command in the desktop of that account, and `pythons`, the whole path of each one;
  `[install]` has `at`, another account, which has the file `only-for-trials` in its folder, and its `python`. Never a password.

## What must never happen

These come before any other goal, and a change that puts one of them at risk is not made:

1. Cela runs a change that no exception allows.
2. Cela gives a password, a token or a key to the agent.
3. Something runs through Cela without being written down first.
4. What the agent writes in a request changes what Cela allows.

In doubt, it refuses and says why. A type is let read more only with a test that shows that what is let through only reads.

## ⛔ Hard limits for whoever develops it

- **No credential** is stored, read or used here: no connection string, token, key, password, or `.env` with real values.
- **No real system** is reached from this repository, by any route: command line, driver, HTTP or browser. Nor is a real install: the folder `cela` of a user is never created, listed or read. On a machine that has one, `python -m base` is
  run only with `--version` or `--help`.
- **The proof against a real system is the owner's**, on their machine: they are given one prompt for the agent there, which asks through Cela, only to read, and answers with counts, types and endings, never with names or values.
- **This repository is public, and what reaches it cannot be taken back.** No file, example, test, comment, commit message or author names a person, a company, or a server, database, subscription, address or ticket of theirs. An example is invented: `example.com`, `contoso`, `dw-dev`, an
  id of zeros. A case that comes from real work is written again with placeholders before it is saved here.

## Commands

- Set up: `python3 -m venv .venv && .venv/bin/python -m pip install -r requirements-dev.txt`. Cela itself needs no library.
- Check: `.venv/bin/ruff check . && .venv/bin/ruff format --check .`
- Test: `.venv/bin/python -m unittest`, or one module with `.venv/bin/python -m unittest tests.<module>`. They use a folder of their own in the system's temp folder and a stand-in in the place of each system, and pass on macOS and on Windows. All of them in less time: `.venv/bin/python trials/suite.py`.
- On Windows, what is staged: `git add -A && .venv/bin/python trials/on_windows.py`. It runs the tests with each Python of the test machine, and goes from the published version to this one with the install line, and to a next one with `cela update`.
- What only reads and shows that an installed Cela works, on a test machine: `cela list`; `cela ask dw-dev --file <a file with a SELECT>`, which ends with `outcome: done` and is refused with `--rows 5001`; and `cela page`, whose **This machine** says the version in use.
- Test environment: Windows with no administrator, and database servers with invented data. There a test may write and delete. Its address is in `private/test-machine.toml`.

## How a change is made

1. **Understand it first.** Read the design, the code to be changed and its neighbours. What is unclear in what the owner wants is asked, one question at a time with a recommended answer; what is a fact is looked up.
2. **Agree on it.** A small change, of one or two files, is said in one line with how it will be verified. A larger one gets a short plan with its goal, what proves it, what must not happen and what is out of scope, and waits for the owner's yes.
3. **Build the smallest thing that meets it.** Plain Python that one person can maintain: no framework, no layer nor option with a single use, no guard for what cannot happen. What is worth fixing beside it is told, not done.
4. **Prove it.** The tests, `ruff`, and the real thing on the test machine when it touches Windows, the install, a driver or a process. A new read or a new refusal has its cases, both ways, in the type's `cases.json`. A failure is reported with its output, and so is what was not tried.
5. **Have it looked at by somebody who did not write it**, when it touches what is let through, a password, the install or the update: one that tests it against its goal, and one that looks for what is wrong or not needed. What they find is checked against the code before it is acted on.
6. **Keep the documents true** in the same change: the design, the map of the code, the glossary, and `CHANGES.md` when whoever uses Cela would notice.

These are the owner's to decide, so they are proposed and wait for a yes: what gets built, a new dependency, a new platform, a change of the format of `config` or `logs`, what a type lets through, renaming or taking out what exists, and every push.

## Publishing a version

Each time with the owner's yes. `main` is what machines install from: the line reads `install/get.ps1`, which asks for the zip beside it, and the page reads `CHANGES.md`. So between versions the code of `main` may go ahead, but those three change only here. What a coming
version brings is written meanwhile under `## Next`, which the page does not show.

1. Write the version in `base/__init__.py`, and turn `## Next` of `CHANGES.md` into its number.
2. Run the check and the tests, on Windows too, with `trials/on_windows.py`.
3. `git add -A && .venv/bin/python install/package.py && git add -A`, then commit.
4. Clone the repository to a new folder and run `.venv/bin/python install/look_for_names.py <clone> private/names.txt`, which has to find none. It only finds the names that it has: read the change too, as a stranger would.
5. Push, and run `.venv/bin/python trials/on_windows.py published`: the line of the README, over the version before and on an account with no Cela.

The numbers stay below 1.0.0 until the owner says that Cela has proven itself in real work. Those up to 0.14.0 were trials, and 1.0.0 to 1.0.2 were published before 0.15.0: none of them is used again, nor named as a version in `CHANGES.md`, which
the page would take for a newer one.

## Conventions

- **Branches**: only `main` is pushed. Work that is not ready stays on a local branch.
- **Commits** are signed `Cela <cela@example.invalid>`, set in each clone before its first commit with `git config user.name Cela && git config user.email cela@example.invalid`, and with no co-author, no name of a tool and no link to a session, and dated in UTC: `TZ=UTC git commit`. Before a push, `git log --format=fuller` says who and when. This goes before whatever the program of an agent says about commits. The message says what changes for whoever uses or maintains Cela.
- **Language**: everything here is in English, whatever the language of the conversation.
- **Python**: 3.12 to 3.14, the standard library only, PEP 8 by ruff, type hints on every signature, docstrings in Google's style. Paths go through `pathlib`. A comment says why, never what.
- **Patterns**: the two of [docs/code.md](docs/code.md#patterns). A file that must never be read half-written goes through `base/files.py`, the only place that moves one into place. A type of system is one folder under `systems/`.
- **Names**: one for each concept, those of the glossary, spelled the same in the code, the logs, the page and the documents. A new term is added there in the same change.
- **Cela looks in one place at a time**, the one that the owner or the agent named: never through several subscriptions, servers or organizations by itself. Whoever watches those systems would take it for somebody exploring them.
- **What Cela sends to a system** carries no name of an agent nor of a model: not in an application's name nor in a comment.
- **What the page shows as "Ran here" is the exact command that Cela ran**, in every type there is and in each new one: the whole line of a program, or each call to a driver with each statement, by `base/ran.py`. Never what the agent asked for said again. It is whole and word for word, with no note of Cela's in it and nothing said in short. Only a password or a token is hidden, and each type has a test of both things.
- **An install or an update never runs a test**, and never writes in `config` or `logs`.

## Glossary

| Term | Meaning | In code |
|---|---|---|
| connection | One system Cela reaches, with what it may do there | `[[connection]]` in `config/connections/<type>.toml` |
| type | The kind of system a connection is: one config file and one way to reach it each | `sqlserver`, `azuresql`, `db2`… |
| exception | An action that changes something, added by the owner to one connection | `allow`; `[exceptions]` in the type's `catalog.toml` |
| runbook | A script that the owner read and approved, which may change things. It runs only while its files are as they were approved. What says which they are is its own file, `runbook.toml` | `systems/runbook/`, type `runbook` |
| repository | A folder where the owner opens the agent, which they named in the page. The page says folder | `config/agents.toml`, `base/page/agent.py` |
| rule | One line of the harness's permissions, such as `Bash(ssh *)`. Each list of them is shown by what the harness does: blocked, asks you first, allowed without asking | `deny`, `ask`, `allow` of `.claude/settings.json` |
| programs | Those that reach the same as a type with no Cela, to be blocked to the agent. The page says the commands that Cela replaces | `programs` in the type's `catalog.toml` |
| approve | What the owner does in the page to let a runbook run as it is now | `approved`, its fingerprint, in `config/connections/runbook.toml`; `approves` in the type's `catalog.toml` |
| environment | dev, uat, pre or prod. In a type that has them, a connection without one cannot be used | `environment` |
| request | What the agent asks, with its id | `request`, `id` |
| answer | What the command prints for a request. A refusal is an answer too | `answer` |
| activity | One line per step of every request, kept for good | `logs/activity/`; steps `received`, `started`, `ended` |
| command | `cela`: `list` and `ask` for the agent; `page`, `sign-in`, `update` and `back` for the owner | `cela` |
| process apart | What runs one request, with its driver's own Python. It ends when the command does | `base/apart.py` |
| settle | Writing the ending of a request whose command was cut | `settle` in `base/running.py` |
| harness | The program around the model, which runs the agent's commands: Claude Code, the agents of VS Code | — |
| version in use | The version of Cela that the launcher runs. An update puts another in its place and keeps the one before | `program/in-use`, `program/before` |
| changed install | One where a file of the version in use is not as it was published. It runs nothing until the install line puts it back | `base/integrity.py`, `ChangedInstallError`, `temp/looked` |
| page | The local web page: the control centre and the monitor | `page` |
| charts | The view of the activity that counts what the agent asked of a system and is over. Each request is done, refused or failed there, and failed is all that went wrong and was not refused | `Monitor.charts`, `ending`, `static/charts.js` |
| reason | Why requests were refused or failed, without what is different in each one, so that the charts count them together | `reason` in `base/page/monitor.py` |
| driver | The maker's library for one type, at one exact version, checked by its fingerprint | `drivers/<name>/<version>-<list>/`, `base/drivers.py` |
| password | What a connection's login needs, typed once by the owner and kept by Windows Credential Manager. In Jira it is a token | `base/passwords.py`, `cela sign-in` |
| linked server | Another SQL Server that one reaches, by a name of four parts. Read only if the owner lists it | `linked_servers` |
| catalogue | The reviewed list of commands of a type reached by commands, such as Azure, with those left out and why | `reads.toml`, `left-out.toml` |
| find | What adding a connection does first, in a type that can say what there is of it on this machine: the owner chooses one. Where it would take looking in many places, such as every subscription, the owner chooses the place first | `find` in its `run.py`, `finds` in its `catalog.toml` and in the activity |

## Gotchas

- Cela runs on Windows and its tests everywhere: what only Windows does is skipped elsewhere, so a green run on another system is not the whole proof.
- The machine has no administrator rights: nothing is installed in Windows, and everything of Cela's lives in one folder, `cela`, in the user's own, but for the images it leaves for the agent in the system's temp folder. The page also changes `.claude/settings.json` in a repository that the owner named, when they save.
- The agent has a terminal as the same Windows user: Cela's limits hold only for what comes through Cela.
- PowerShell and `cmd` run `cela.exe`, which `cela use` makes, and Git Bash runs `cela`. `cela.cmd` is what is left where a machine does not let that program run: `cmd` changes what is typed after it (`%name%`, `&`, quotes, new lines). So SQL goes only by `--file`.
- A machine may have a trial version from before 0.15.0, never published. What it left is passed over, and its config, passwords, drivers and activity go on being read.
