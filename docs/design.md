# Cela: design

Status: approved
Decisions: [decisions.md](decisions.md). What each type lets through: [what-may-run.md](what-may-run.md). How each is reached: [connections.md](connections.md). The code: [code.md](code.md)

## Problem

An AI agent works on the same Windows machine that reaches a company's systems: databases, Azure, Jira, Linux servers. It is useful there, but
it must not see a password nor change anything the owner did not allow. Cela is the one tool
for all of them: the agent asks it with a command, and Cela decides, runs it and writes it down.

The **owner** is the person who works on that machine: they install Cela, add the connections and answer for what the agent does.

## Requirements

- **Must**
  - The agent asks with one command, on the same machine, and the answer is what the command prints. It works from any harness that can run a
    command (Claude Code, the agents of VS Code, others later) and from a script.
  - The agent asks which connections there are. One the owner adds needs no other change.
  - Every connection only reads. What changes something is an exception the owner adds to that one connection, or a script that they read and approved, a runbook. In doubt, refuse. A password, a
    token or a key is never handed over, exception or not.
  - A read of a database brings up to 5,000 rows.
  - A local page adds, changes, tests and pauses the connections, and is the monitor of what is asked. It also shows what the agent may do by itself in each repository that the owner names, and changes it when they say so.
  - Everything asked, each step and what came back stay on that machine.
  - No agent's or model's name is sent to a system.
  - One line in a terminal installs it from a public repository, with no key and no account.
- **Timing**: several requests at the same time. A request ends within 100
  seconds unless it asks for longer, up to 5 minutes. A runbook has the time that the owner approved, up to an hour.
- **Where it runs**: Windows, with no administrator, and Python 3.12 to 3.14.
- **Constraints**: one maintainer, who has to be able to read and fix all of it. Plain Python, no framework.
- **Blocking harms**: (1) Cela runs a change that no exception allows; (2) Cela gives a password, a token or a key to the agent; (3) something
  runs through Cela without being written down first; (4) what the agent writes in a request changes what Cela allows.
- **Out of scope**: stopping an agent that goes round Cela (see the risks); the repositories, which the agent edits on the disk, but for the permissions of the agent there;
  a server many people use; macOS and Linux as the machine; for now, Databricks,
  SAP HANA and BigQuery.

## Done when

- An agent works a real week through Cela, with no other tool for those systems, on each type.
- The cases of today hold, refused and let through, of every type.
- The activity of each week adds up: each request received has exactly one ending, and the answer that was given is on the disk.

**How the real proof is taken**: no real system is reached from where Cela is developed. The owner is given one prompt for the agent of their machine, which asks through Cela, only to read, and answers with counts, types and
endings, never with names or values.

## Architecture

| Piece | What it does | Made with |
|---|---|---|
| The command, `cela` | Takes one request, writes it down, checks it, has it run, prints the answer and ends. Nothing stays open | Python, with no library besides |
| The process apart | Runs that one request with the connection's login and its driver, within a time limit | The driver's own Python |
| The types, `systems/<type>/` | What each kind of system lets through, and how it is reached | One folder of code each |
| The page | Changes the config, shows the activity, installs drivers and says when there is a newer version. Opened when wanted | Python's web server on 127.0.0.1; HTML, CSS and JavaScript |
| `config` and `logs` | What is connected and allowed; the activity, the answers and the history | Text files |

The command and the page never talk to each other: they share the files. Each works with the other closed.

### One request

`cela ask dw-dev --file query.sql`. What is asked goes in a file in every type, or by the standard input with `--file -`, but not from PowerShell 5.1, which may change the accents of what it sends. SQL and a command of MongoDB go only so. The other types also take it as arguments, for what has none of `& | < > ^ %` or `"`, as `cela list` says beside each one.

**What is typed after `cela` goes by no `cmd`.** PowerShell runs `cela.exe`, made on the machine by its own `pip`, and Git Bash the script `cela`. By `cela.cmd`, `cmd` would read it: an argument with several lines is cut, `%name%` is replaced, and an `&` inside quotes runs another
program, which Cela would neither see nor write down, though the harness allowed only `cela ask`. Where a machine does not let `cela.exe` run, the install says so, `cela.cmd` is what is left, and `cela ask` is not to be allowed there without a question from PowerShell.

1. The command makes the request's id and a folder for it, `temp/run/<id>/`, and holds a lock there for as long as it lives. It reads the connection from its
   file, once, and writes `received` with the whole request. A change made in the page holds from the next request.
2. It refuses if the connection does not exist, is paused, has no environment in a type that has them, or its driver is missing.
3. The type's check answers "read", or the list of actions, or refuses. Every action has to be in the connection's `allow`.
4. It writes `started` with that verdict, and only then gives the request to the process apart.
5. It keeps the answer in `logs/answers`, writes `ended`, and prints the answer. A refusal is an answer too.

The answer goes to the standard output and everything else to the error output, both in UTF-8 whatever Windows says. The command ends with 0 when the outcome is `done`, also when only the first
rows were asked for, which the answer says.

**Several at once.** Each request has its own folder, lock and process, so one that is slow holds nobody. They share one thing, the day's file of the activity: a
lock, in a file of its own, is held for each line written there and waited for up to 10 seconds. A step that cannot be written down stops the request before the next one: nothing runs.

**When it takes long.** Harnesses cut a command: Claude Code after 2 minutes, if it is not told otherwise. So Cela ends a request by itself 100 seconds after the command began, all included, and says so:
"ask again with `--seconds 300`, and give the command that long in your terminal". `--seconds` never goes over the type's own limit, 300 at most, but for a runbook, which always has the time that was approved with it: stopped before, it would leave its work halfway. A standard input that nobody closes is waited for 30 seconds. The process apart is stopped 2 seconds before the time is over, and
each type sets on the server a little less still, so it is the server that stops and says so.

**When it is cut halfway.** Between the command and the process apart there is a small one that does only this: when the command is gone, its input closes and it stops the process apart with all that it started, the Azure CLI
among it. The connection closes, and a read is asked again. A harness that cuts a command stops its shell, and Git Bash leaves outside what it started: there, the launcher tells
the command which shell it is of, and it ends with it. A harness that is itself killed, or that leaves the command in the background, does not cut it: the request ends by itself, at the latest when its time is over. What the dead command did not write is settled by the next one, once it has given its own answer, or by the page when it opens:

1. It looks at the folders in `temp/run/` that are over a minute old, so one that is being made is never taken for a dead one. One whose lock is held is alive, and is left alone.
2. Having taken the lock of a dead one, which only one process can, it makes sure the process apart has ended, by the lock and the number that this one keeps, and stops it if not.
3. If the activity has no `ended` for it, it writes it: as the kept answer says, if there is one; `interrupted` if nothing had started or it was a read; and `may have been
   applied` if it was a change. Nothing is ever run again by itself.
4. It deletes the folder, and a command says on its error output which request it settled and how it ended, so the agent knows of its own that was cut. The folder of a change that may have been applied waits, though its ending is written, for whoever asks next for a change on that connection. One that cannot be deleted is marked as `told`, so that it is not said twice.

**A change is not repeated by accident.** A request that is a change first settles the dead ones of its own connection, those under a minute old among them if they have `received`. If one of them was a change that
may have been applied, the new one does not run: it says so, and the agent looks before it asks again.

### How much an answer has

In the databases, 200 rows, or up to 5,000 with `--rows`. The agent looks at something in particular, counts or groups, and more would only fill its conversation. Over that Cela refuses, and says to filter, count or group, or to give the
person the script that takes the data out, for them to run. An answer that has less than there was says so. The only other limit is 50 MB, for a few rows with a huge text each, since every answer is held in memory and kept on the disk. The page shows the first 1 MB of one.
A statement has up to 1 MB.

### Which connections there are

`cela list`, or `cela list db2` for those that match. For each: its name, system, environment, `about` (the owner's words on what is in it), databases, what it may
change, whether it can be used now, and how to ask it. Never the server nor the login. It is written down like any request.

### How the agent knows

The command is tied to no harness. The README has a few lines for the instructions of the agent's own repository: use `cela` for the company's systems, begin with `cela list`, put the SQL in a file, what
to do with a refusal. And the permissions to paste in each harness: `cela list` and `cela ask` without a question; `cela page`, `sign-in`, `update` and `back`, and the folder `cela`, denied. The owner
puts them there.

**What the agent may do without Cela** depends on the connections there are: with one to a Linux server, `ssh` is a way round. So the page has a view for it, **Agent**, for Claude Code and the Claude agent of VS Code, which read the same files:

- The owner names the folder where they open the agent. The view begins with their connections: for each type, the commands that Cela replaces and whether the agent can still run them there. After that come the commands of Cela that are only the owner's, and all the rules of its `.claude/settings.json`: what is blocked, what it asks and what it lets run. Each rule is said in words beside how the file writes it, and one of a form that Cela does not know is shown as it is. The rules of its local file and of the owner's personal one are there too, only to read.
- Each type says in its `catalog.toml` which programs reach the same with no Cela, such as `az` or `ssh`. The view says, for the types that have a connection, whether they are blocked there, with a button to block them and one for all, and the first connection of a type offers it. Nothing is blocked by itself: a block is of the program, so also for what has no connection yet.
- A program counts as blocked only if there is a rule for each way of calling it: by its name from PowerShell and from Git Bash, and there also with its ending, `ssh.exe`, which PowerShell takes for the same and Git Bash does not. With one missing it says so, and with a file that cannot be read it says that it is not known.
- A change is seen before it is saved, rule by rule. One that takes out a block, or a question, shows every rule by which something runs without a question, whatever it is of: which rules cover the same is for the harness to say, and Cela does not guess it. A command is added there; a rule of files or of another tool is only taken out. Only that list of that file changes, as text, so that the rest stays to the letter. It is not written if the file changed since it was read, has a mistake, or is reached by a link. The commit is the owner's.
- The browser is given the rules, the names of the variables and those of the hooks. The whole file, whose values may be a secret, it is given only when the owner asks to see it.

It is the only file of another program that Cela changes, and neither an install, nor an update, nor the command ever does.

### The folder

Everything is in `C:\Users\<owner>\cela`:

```
cela/
  program/0.19.3/          the version in use and the one before
  drivers/<name>/<version>-<list>/
  config/app.toml          whose systems these are, which the page shows
  config/agents.toml       the repositories that the view Agent shows
  config/connections/      one file per type of system
  config/before/           every version that a change replaced
  logs/activity/           one file per day, one JSON line per step
  logs/answers/            what the agent was given
  logs/history/            what is over 30 days old
  temp/run/<id>/           a request that is running
```

Out of it there is only `AppData\Local\Temp\cela-images\<id>`, with the images that a request of Azure DevOps left for the agent to open, since the agent is told not to read `cela`. Each request, once answered, deletes those of over a day ago.

- Installing, updating and going back never write in `config` or `logs`.
- Only the page writes `config`, and only if nobody changed the file since it read it. A file with a mistake refuses its own connections and the rest go on.
- Nothing in `logs` is deleted. Each request, once answered, moves what is over 30 days old to `history`.
- **A machine with a trial version, older than 0.15.0,** keeps its connections, passwords, drivers and activity. What that version left and nothing uses any more is passed over, and the page says it, for the owner to delete. The install line does not go on while
  an older one that stays open is running, and says so.

### Logins

None is in a file of Cela's. Azure and Azure SQL use the session that `az login` leaves on that machine. SQL Server uses the Windows session where it can. A password is typed once, in the terminal
that **Sign in** opens, and Windows Credential Manager keeps it. The process apart reads it there by itself, so it never passes through the command.

### The page

`cela page` opens it in the browser. It listens on 127.0.0.1 only, with a new key at each start, without which it answers nothing. The key is given to the browser and never printed, since the agent may read what a terminal shows.
It refuses what another website sends, and puts what comes from the agent or from an answer only as text. What runs now is what holds its lock in `temp/run/`. **Test** runs the type's one fixed read, as a request like any other, and
the activity says that it was the page's.

It opens on the activity: the requests, what ran, every step, and the charts. The charts count what the agent asked of a system and is over, from the same files and with no other: how it ended each day, why not, by type and by connection, and how long it took. What was refused is apart
from what failed, since a refusal is Cela doing its work. Each number of a type, a connection or a reason is as long as the list that it opens.

### Installing and updating

One line in PowerShell: `irm <address>/install/get.ps1 | iex`, as the [README](../README.md#install-and-update) has it.

1. The script that the line runs has written in it which version it is of, and the fingerprint of its one file, `cela-<version>.zip`, which is beside it. It brings that file by HTTPS, with the machine's own network settings, and installs nothing if it is another.
   Inside there is `install.ps1`, which looks for Python, leaves the version in a folder of its own in `program`, makes sure that it starts, and puts it in use as the last thing. An update takes the Python of the version in use, if it is still there, since the drivers were made with it. Only one install runs at a time. It needs no Git, and Cela needs no library: PyPI is only for the drivers.
2. It leaves `cela` where PowerShell and Git Bash find it, with `cela.exe` as its last act. The one of before is moved aside first and put back if the install fails, and the first time it opens the page.
3. Run again, or by `cela update`, it brings the newest version, and touches neither `config` nor `logs`. The version in use and the one before are kept.
4. A machine that does not reach GitHub is given the same file by hand: it is unpacked anywhere, and its `install.ps1` is run.

**Updating is `cela update`.** It asks where its version was published which one there is, brings its one file, looks at its fingerprint and runs the `install.ps1` inside, as the line does. It does not run the line itself: an antivirus takes for an attack a program that has PowerShell run what it brings. Where a file of Cela's was changed it brings nothing, and only the line puts it right. The page, when it opens, reads the list of changes there, and if there is a newer one it shows what it brings and that command to copy. A driver that the new version changes is installed from the page, as any other. A request that is running
goes on with the version it began with. If anything fails, the one in use stays. `cela back` returns to the one before. Nothing is installed by itself.

**What runs is what was published.** A version says the fingerprint of all its files, and Cela looks at them again before a request if the last time was over an hour ago, each time the page opens, and before a version is put in use. If one was edited, damaged, added or lost, no request
runs, nor a test, a look for what to add or the installation of a driver: the answer says so, and so does the page, in the place of all that it shows if it opens then and at the top if it was open, and it is looked at again each time until it is well. The install line puts the files back and leaves the `.venv`, which an open page uses. When it was last well is in `temp/looked`. `config` and `logs` do not count, nor do the drivers, the
`.venv` and the launchers, which each machine makes. It finds a mistake or a damaged file, not somebody who means to go round it: whoever can edit a rule can edit this too.

**Cela is made in the repository that it is installed from.** The zip has only what a machine needs: the program, the README, the changes and the documents on systems. It is made from the same commit that publishes it, and a machine reads nothing else of the
repository. Since what is there is public for good, a script looks in it for the names on a list that is kept outside git, before each push.

### The drivers

As they are ([connections.md](connections.md)): the maker's own, at one exact version, checked by its fingerprint, in a folder of its own, installed by the owner's click and never by the command.

## Milestones

Each one is used before the next. What is built is proven first on a test machine, with invented data.

| # | Milestone | Done when | Status |
|---|---|---|---|
| 1 | **Every type reads**, with one command, the page, the drivers and the install line | On the test machine, from PowerShell 5.1 and 7, from Git Bash and from an agent: a read comes back and what writes is refused; what is asked arrives exactly as written; 20 at once give 20 answers, each with one ending; one that is cut leaves no process and one ending; one line installs it on a clean account and updates it, and one that fails leaves the version in use; `config` and `logs` stay as they were | done |
| 2 | **Published, and proven for real**, one type at a time | The line installs it on a real machine; each type has a real week, with its reads and one refusal; the week adds up; and what [backlog.md](backlog.md#to-be-proven-on-a-real-system) leaves to be proven of it is answered | todo |
| 3 | **The first exceptions**, on SQL Server and Azure SQL in dev: INSERT, UPDATE, DELETE, a named EXEC | One allowed changes exactly its rows, and on another connection it is refused; every case of the four shapes holds; one that was cut is not run again before the agent is told; the command cut at each point, from each harness, leaves the change whole or undone and says which, or says `may have been applied` | todo |
| 4 | **Runbooks**: a script that the owner approved | One runs to its end on the test machine and its answer comes back; with any file changed, or an option that it does not have, nothing runs; one that is stopped or cut leaves no process and is not run again before the agent is told; the owner's own one leaves the same file by Cela as without it | done |
| 5 | **Snowflake** | Its reads and one refusal on the real system | todo |
| 6 | **What the agent may do by itself**, in the page | On the test machine: a repository shows its rules and whether they block what its connections reach; a block that is saved changes only that list; Claude Code refuses the program from PowerShell and from Git Bash, also in a session that was open, and `cela ask` goes on; a file with a mistake, or changed meanwhile, is not written; no value of the file reaches the browser until the owner asks to see it. And on the owner's machine, the agent of VS Code refuses it too | awaiting OK |

## Risks and open questions

- **The agent can go round Cela.** It has a terminal as the same Windows user, so it could change Cela's config, read what Credential Manager keeps or use the systems' own programs. It is accepted as unlikely. The harness's permissions make it less so, and the page helps to set them, but they go by what is typed: a program called by its whole path, from a script or another shell or, in Git Bash, in capitals, is not stopped. A login that only reads is the real protection.
- **What a harness makes of its permissions may change with its version.** What the view says was tried with Claude Code 2.1.304, the one inside VS Code 1.151. That one passes over a whole file when some setting has a wrong value, such as a number for the model: the view knows it of the lists of rules, the mode and the extra folders, and says that it does not of the rest. It does not read what a company sets for the whole machine, and a rule of the owner's local file may hold what they once let run, whole: the view shows its first 100 letters.
- **A machine may not reach GitHub.** There the owner carries the file by hand, and each update.
- **The machine's network may put its own certificate in between.** The line goes by Windows' own proxy and authorities. The page and `cela update` go by the authorities and by a proxy that is written in Windows, not by one that a script chooses: there they say that nobody answered, and the line still works.
- **The harness of VS Code may cut a command, or change what is typed, in its own way.** Its limit is not known: milestone 2 finds out.
- **An install that is cut in its last second leaves no `cela.exe`**, and PowerShell with `cela.cmd` until the line is run again, with nothing that says so. The README says when an install has ended.
- **What is published cannot be taken back.** So it is looked at before each push, for names and as a stranger would read it.
- **Many requests at once** are many sessions in the systems, and many Azure CLIs on one session's files, which nobody has tried. There is no limit in Cela for now: the activity of the first week tells whether one is needed.
- Answers hold the company's data, on that machine's disk, for good. If the machine is wiped, so is the history.
- Most types have met only the servers of a test machine, with invented data: what is left is in the backlog.
