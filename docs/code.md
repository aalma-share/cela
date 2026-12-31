# Cela: the code

Where each thing is, the two patterns that the code repeats, how it is proven, and how the lists of commands were made. What Cela does and why is in [design.md](design.md).

## The map of the code

`base/` is what every type shares, and each type is a folder of `systems/`. The tests mirror them.

| Piece | What it does |
|---|---|
| `install/get.ps1` | What the install line runs: it brings the version's one file, looks at its fingerprint, and runs the `install.ps1` inside |
| `install.ps1` | Installs the version of its folder: Python found, a folder of its own in `cela\program`, `.venv`, `cela use`, and `cela` on the user's path |
| `install/package.py` | Makes the zip of a version from what is staged, and writes its fingerprint in the script of the line. It publishes nothing |
| `install/look_for_names.py` | Looks for the names of a list kept outside git in a clone of the repository, its zip and its commits |
| `trials/` | What proves a version on the test machine, and is never installed: every test in less time (`suite.py`), the install line and `cela update` on an account only for trials (`install.py`), and both from the machine where Cela is made (`on_windows.py`) |
| `base/command/cli.py` | `cela` and its commands: `list` and `ask` for the agent; `page`, `sign-in`, `update` and `back` for the owner; `use`, which only an install runs |
| `base/carry.py` | One request from beginning to end: written down, checked, run, answered |
| `base/running.py` | The folder and the lock of a request that runs, which ones run now, and the end of what was cut |
| `base/apart.py` | The process apart: what starts it, gives it the request and stops it at its time, and what it does itself |
| `base/ran.py` | What a driver was asked, for the activity: each call as it was made, with `***` in the place of a password |
| `base/limit.py` | How many seconds a request has left, for its type to tell its server |
| `base/caller.py` | Ends the command with the shell of Git Bash that ran it, which Windows would not |
| `base/processes.py` | A program that ends with whoever started it, and with all it started itself |
| `base/request.py` | The request and the answer: their fields and the id |
| `base/activity.py`, `base/activity_reader.py` | Writes the activity, one JSON line per step before the step is taken, and reads it back |
| `base/history.py` | Moves the activity and the answers of more than 30 days to `logs/history/<month>/`, by whole files |
| `base/listing.py` | What `cela list` answers |
| `base/systems.py` | The types there are, read from their folders: what the page shows of each, and where its check and its run are |
| `base/config.py`, `base/config_edit.py` | Reads the connections; changes one in its file and leaves the rest as the owner wrote it, keeping what it replaced |
| `base/json_edit.py` | Adds to a list of a JSON file, or takes out of it, and leaves the rest as it was written |
| `base/files.py` | Writes a file whole, reads one without following a link |
| `base/folders.py` | Where everything is inside `cela`. The tests point it at a temporary folder, never at a real install |
| `base/lock.py` | A lock held by one process at a time, free as soon as that process ends |
| `base/drivers.py` | How a driver is described, whether it is installed, and its installation in a folder of its own, with its own Python |
| `base/passwords.py` | Keeps a password in Windows Credential Manager and reads it, asking Windows directly |
| `base/names.py` | The names that every type reads the same way: of a file with a secret, of an agent, and of a connection that is found |
| `base/trust.py` | Whom Cela believes when a server proves who it is: the authorities that Windows trusts |
| `base/text.py`, `base/errors.py` | Text made safe to show; the refusal every check raises, and the one line a failure nothing foresaw becomes |
| `base/update.py` | Puts a version in use, writes its two launchers, goes back to the one before, looks for a newer one, and brings it |
| `base/integrity.py` | Looks that the files of the version that runs are the ones that were published. `install/package.py` makes the same fingerprint, and a test holds the two together |
| `base/launcher.py` | Makes `cela.exe`, by which nothing that is typed after `cela` is read by Windows' `cmd` |
| `base/page/` | The page: its server on 127.0.0.1 (`server.py`), what the owner does in it (`page.py`), the activity as it shows it, with what its charts are drawn from (`monitor.py`), what the agent may do by itself in a repository (`agent.py`), and its HTML, styles and scripts (`static/`) |
| `systems/azure/` | Azure: the list of commands with the options of each, the check and the run. `start.py` is what the Azure CLI's own Python runs, and Cela never imports it. `factory.py` finds out why a run of Data Factory failed, and `kql.py` keeps a query of the logs inside them. Azure DevOps uses three of its modules too: how a command is read (`arguments.py`), how the Azure CLI is started (`cli.py`) and who is signed in (`session.py`) |
| `systems/devops/` | Azure DevOps: its commands, the addresses and the parameters of `az rest`, the check, and the run with nothing that the owner saved. `images.py` brings the images of a work item |
| `systems/sql/` | What every database shares, and no type of its own: how a statement is read as text (`text.py`), the check that it is one read (`guard.py`), with the words of each engine in its type, the address and the password of a login (`connect.py`), and the rows as text (`answer.py`) |
| `systems/sqlserver/` | SQL Server: its words, the procedures that only read, the linked servers, the sign-in and the run |
| `systems/azuresql/` | Azure SQL: its settings, the token of the owner's `az login` and what there is to add. The check and the run are SQL Server's, and who is signed in is Azure's (`systems/azure/session.py`) |
| `systems/db2/` | Db2 on Linux, UNIX and Windows: its words, the modules that a read may call, the tables of other servers, the sign-in and the run |
| `systems/oracle/` | Oracle: its words, the packages that a read may call, the links to other databases, the sign-in and the run |
| `systems/postgresql/` | PostgreSQL: how its texts are written, its words, the sign-in and the run |
| `systems/ibmi/` | IBM i: its words, its driver of Java with the Java that it runs on, the sign-in and the run |
| `systems/mongodb/` | MongoDB: the commands with what each takes and the stages of an aggregate (`reads.toml`, `left-out.toml`), the check of a command in JSON, the sign-in and the run. It takes from `systems/sql/` what is not of SQL: how a request is read, the address, the password, and how much fits in an answer |
| `systems/runbook/` | A runbook: what its file says and its fingerprint (`definition.py`), whether it is the one approved and what it is asked with (`check.py`), and the run of its copy (`run.py`) |
| `systems/jira/` | Jira: what may be asked (`check.py`), the interfaces that only read (`addresses.py`), and the request, always a GET (`run.py`) |
| `systems/linux/` | A Linux server by SSH: how the agent's line is read (`line.py`), the commands and what each takes (`commands.py`, `reads.toml`), the names of the files that are not read (`secret_names.py`), the check, what the server's shell is given (`script.py`), the connection (`ssh.py`) and the run. `on_the_server/` is what finds and reads the Airflow there: Cela never imports it |

## Patterns

- **A type of system is one folder under `systems/`**, as [what-may-run.md](what-may-run.md#the-shape-of-a-type) lays it out: `catalog.toml`, what the page shows;
  `check.py`, what decides; `run.py`, what runs, with its one fixed read for "Test"; and a test that holds the catalogue
  and the check together. The command and the page find a type by its name and know nothing else of it.
- **A file that must never be read half-written is written to a new file beside it and moved into place**: the config
  only if nobody changed it since it was read; an answer only if it is not there yet. `base/files.py` is the only
  place that does it.

## How it is proven

- **The tests**: Python's own `unittest`. Each one gets its own `cela` folder in a temporary folder, never the user's, and the command runs in processes of its own, with a stand-in in the place of a system. Nothing reaches a real one. What is common to every type is tried with one that only the tests have, `tests/type/host/`.
- **The cases** of a type are in its `cases.json`: what goes through and what is refused, each with a label that says why it is there. A change of a check runs them all. `tests/systems/never.json` has, for each line that the page shows under **Never**, a request that is refused for that reason: a line without one fails.
- **On a Windows test machine**: the same tests and the install line, by `trials/on_windows.py`, and the installed command against real servers with invented data. What was proven there with each driver is in [connections.md](connections.md#what-was-proven-on-the-test-machine).
- **On a real system**, by the owner: [backlog.md](backlog.md#to-be-proven-on-a-real-system) has what only one can show.

## How a command gets on a list

A type that is reached by commands reads only what is on its list, `reads.toml`. Nothing is there for its name: each one was followed, and a newer version of the program is not trusted until it is done again.

**The Azure CLI.** Two versions, 2.88.0 and 2.92.0, were opened with the network cut, and each of their 6,005 commands was followed down to the calls it makes. 2,266 are named as a read. One of them is on the list when, in both versions:

1. every call it can make is a GET, to an address under `/subscriptions/<its own>`;
2. no field of what it answers is a credential, by its name, by the name of what it is in or by what Microsoft's library says of it, unless Microsoft says that a read never brings it;
3. it writes no file, opens nothing, never waits, and is not being taken away.

What could not be followed that far stays out, with its reason in `left-out.toml`, but for some that were read by hand. Then each command of the list was run in both versions, once with each of its options, with a stand-in that answered in place of the network, while another subscription was the chosen one: none asked for anything of that one, wrote a file or started a program.

- A few ask with a POST that only reads: three of the directory's groups, the names of an app's settings, connection strings and function keys, `webapp show`, `functionapp show` and `containerapp logs show`.
- Left out of the options: `--next-token`, which carries the address the session's token would go to; whole ids and addresses; what may add a secret to an answer (`--expand`, some `--include-…` and `--show-…`); a login; and the management groups.
- Some run only with one fixed `--query`, because the rest of the answer may have a credential in plain text: deployments and their operations, the settings and connection strings of an app, of which only the names come, and Redis.
- `az rest` only asks with a GET, to Microsoft's own addresses, with parameters that are on a list: others add a credential to an answer that has none.

**Azure DevOps.** All the commands of Microsoft's extension that read and bring no credential, each run with each of its options in the extension's own code, with the network cut, in the versions of the CLI and of the extension that go together. Left out: `--open`, which opens a browser; `--detect`; and what brings the environment of an
agent's machine. Of its REST interface, no signed links, service connections, secure files nor attachments, but for the images of a work item, and a file is never asked for by git's id, which has no name to look at.

**Data Factory.** Every read of the extension `datafactory`, 1.0.4, but for those whose answer is a key or a token, or that only wait.

**Linux.** Each command was looked at in its manual and run, with each of its options, on Debian and on Ubuntu, leaving no file behind.

**Jira.** The interfaces whose GETs only read, by its documentation of Data Center, 8.14 and later.

**MongoDB.** Each command with each thing that it takes, and each stage of an aggregate, run on servers from 4.4 to 8.2.
