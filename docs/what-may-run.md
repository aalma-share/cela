# Cela: what may run

What each type of system lets through and why. [connections.md](connections.md) says how each system is reached.

**Today every connection only reads, but for a [runbook](#runbooks)**, a script that the owner read and approved. What this page says of the exceptions of the other types is the shape that they will have.

## The shape of a type

Each type of system is one folder of code:

```
systems/sqlserver/
  catalog.toml    its name, its fields, what it reads, the exceptions it offers, what is never allowed, and the
                  programs that reach the same with no Cela, which the page can block to the agent
  check.py        check(request, connection) -> "read", or the actions it makes, or a refusal
  run.py          run(request, connection, verdict) -> the answer;  test(connection) -> one fixed read;
                  find() -> in some types, what there is to make a connection of. Where that would take looking in
                  many places, it gives those, and find(place) looks in the one that the owner chose
  driver.toml       its driver, when it needs one: the name, the version, the maker, the licence, the size and the maker's page. In ibmi also the address and fingerprint of the JT400 file and of Java, which are not Python packages
  requirements.txt  with it: every Python package that Cela uses of it, by its exact version and fingerprint
  reads.toml        in a type reached by commands: every command it reads, with its options; left-out.toml, the ones left out and why
  icon.svg
```

`systems/azuresql/` has its own catalogue, fields and sign-in, and uses the driver and the check of `sqlserver`. What every database shares, how a statement is
read and how its rows are written, is in `systems/sql/`, which is no type and has no catalogue.

`catalog.toml` is what the page shows; `check.py` is what decides. `tests/systems/never.json` holds the two together: each line of `never` has there what is asked and why it is refused, and a line without one does not pass the tests. The owner's
choices are in the connection, one file per type of system:

```toml
# connections/azuresql.toml
[[connection]]
name = "dw-dev"
environment = "dev"
about = "Orders, invoices and the load log"
server = "example-dev.database.windows.net"
database = "dw"
subscription = "00000000-0000-0000-0000-000000000000"   # optional: it only says in which tenant its token is asked for
signs_in_as = "reader@example.com"
allow = ["INSERT", "UPDATE", "EXEC dbo.load_daily"]   # its exceptions, once there are
```

No `allow` means it only reads, and no `encryption` means encrypted with the certificate checked. `about` is optional and is what the agent chooses by when the name does not say it. `environment` is needed in a type that has them: a connection with none cannot be used,
so every request to it is refused saying why, and the page marks it until the owner gives it one. The page asks twice before adding an
exception to production. Changing it, for one connection or for many,
never takes one click: the page names each one with what it has and what it will have, asks for a tick when any is
production today, and lets the change be undone.

**What ran is written down as it ran**, in every type, and the page shows it as "Ran here": the whole line of the program, as Windows is given it, or each call to the driver and each statement sent. It is never what the agent asked for said again, which is in "Asked". It is whole and word for word, with no note of
Cela's in it: after the `ssh` of a Linux server comes all that its shell is given, with the lines that look for secrets and the program that reads Airflow. Only a password or a token is hidden, as `***`. What a program is given by its environment is not there, nor are the time that a driver is told to wait and what ends a session. Of a request that Cela itself had to stop for its time, nothing is: the process that knew it was stopped. A new type writes it with `base/ran.py` and has a test that it is what ran and that no password is in it.

**Databases.** Whatever only reads, or does no harm, goes through with nothing to tick. The read check lets through one SELECT per
request, no second statement, and what cannot be read for sure is refused. Every database of the server is read, and so are the catalogue, the
statistics, the plans and what other sessions run. What stays out, in each engine: what returns a password, its hash or a key; in SQL Server the commands of the jobs, which often have
one, but not in the others; what opens a file of the server, or another server that the owner did not list; and what holds a lock or uses up a number of a sequence. What a write
needs is new code, not a looser read check: one narrow shape per action, and anything outside the shape is refused.

| Exception | The only shape it lets through |
|---|---|
| `UPDATE` | One UPDATE, one SET and one WHERE, in that order. Outside parentheses, no SELECT and no FROM |
| `DELETE` | One DELETE FROM and one WHERE, in that order. Outside parentheses, no SELECT and no other FROM |
| `INSERT` | One INSERT INTO, from VALUES or from one SELECT. Never from EXEC |
| `EXEC dbo.load_daily` | That procedure by that exact name, with values written out as its arguments. Nothing before or after |

In the first three, the table is written `schema.table` and is in the connection's own database, the only one that may be written. No WITH before, no OUTPUT. A join goes in a subquery inside the WHERE. Every other
word the read check refuses stays refused in all four. "Outside parentheses" is what catches two statements written as
one, `UPDATE dbo.a SET x = 1 SELECT 1 WHERE 1 = 1`, whose WHERE is not the UPDATE's. These come first, on SQL Server and Azure SQL, which share the check. Another verb or
another engine is offered in the page only once it has its shape and its cases: `TRUNCATE TABLE`, `CREATE TABLE`,
MERGE. Creating or changing a procedure, a function, a trigger, a user, a role or a permission is never offered: an
allowed `ALTER` could put a DELETE inside a procedure the agent may run.

| File | Reads | New shapes of read, to be written |
|---|---|---|
| `sqlserver.toml` | SELECT of every database of the server, `sys` views, statistics, Query Store, the jobs and their history, and the procedures of the server that only read, such as `sp_help`, `sp_helptext` and `sp_who2`. A linked server, only if the owner lists it | — |
| `azuresql.toml` | The same, of the one database that the connection is, with no jobs and no linked server | — |
| `oracle.toml` | SELECT and WITH: every table, view and function that its login reads, the views `ALL_`, `DBA_` and `V$`, the code of an object, and the functions of Oracle's packages that only read. A link to another database, only if the owner lists it | — |
| `db2.toml` | SELECT, WITH and VALUES: every table, view and function that its login reads, `SYSCAT`, `SYSIBMADM` and the functions `MON_GET` | — |
| `ibmi.toml` (AS/400) | SELECT, WITH and VALUES: every table, view and function that its login reads, the catalogue, and the services of `QSYS2` and `SYSTOOLS` that only read | — |
| `postgresql.toml` | SELECT, WITH, VALUES and TABLE: every table, view and function that its login reads, the catalogue, the statistics and what is running now; SHOW; and EXPLAIN of a read, also with ANALYZE, which runs it | — |
| `mongodb.toml` | One command in JSON: find, aggregate, count, distinct, the collections, the indexes, the statistics, what is running now, the log, the settings, the replicas, and explain of a read. Each command with what it takes, and each stage of an aggregate, is on a list | — |
| `snowflake.toml`, planned | SELECT, GET_DDL | SHOW, DESCRIBE |

**Azure, and every system reached by commands.** The catalogue lists each command with the options it takes, reviewed
once: the reads, which every connection has, and the ones that can be added. Each is written by its exact name and no pattern decides, so
what is not on the list is refused whatever it is called. Azure's reads are the ones that its CLI's own code proves to only ask, to stay in the
subscription and to answer with no credential; the ones named as a read that did not pass are on a second list with the reason, which the refusal gives.
The page shows every command a connection reads. The owner adds one that changes something from the page, tied to
its resource group and name. A command the catalogue does not hold is refused and shown in
"Refused requests"; adding one that nobody reviewed comes later, as the exact command with its exact options and a
warning, and never for one known to return a secret.

The session is the one the owner's terminal uses, so nothing is taken from what that terminal has chosen:

- Cela adds the connection's own subscription to every command, so `az account set` in a terminal changes nothing here. The token of Azure SQL is asked for with one too, which only says the tenant: a connection that
  gives none works while the account is in a single tenant, and is refused if it is in several.
  A request that names another one, in an option, a resource's id or an address, is refused. A workspace, an application or a key vault asked for by its own name or id
  carries no subscription: there the login's permissions are the limit, and the activity shows what was asked.
- The directory (`az ad`), the names in `az role assignment list` and `az rest` outside Azure's own management address go by the tenant the terminal has chosen, whatever the
  subscription. So when that tenant is not the connection's, those are refused, and the answer says to choose a subscription of it.
- The defaults saved in the CLI, such as a resource group or a table in place of JSON, are not used: an answer would be of one group, with no sign of it.
- A resource read whole, by its id or its address, is of a type on a list, since some answer with a credential even to a read. The parameters of `az rest` are on a list for the same reason.
- The Azure CLI changes one thing by itself: when a read finds a service that the subscription has not registered, it registers it. Cela starts it told not to, so the read fails and says so.
- Before each request it looks at who is signed in, with `az account list --all`: **every account there has to be the connection's `signs_in_as`**, and its subscription in its `tenant` when it gives one.
  If not, nothing runs, and the answer and the page say which account to sign out. One account is the usual case, and then this never shows. Looking only at the subscription's would not do: `az rest` outside Azure's
  own management address and `az ad` use the one the terminal has chosen, and Azure DevOps tries every account signed in until one is accepted. So two connections with different accounts do not work at the same time.
- Azure DevOps falls back on a token saved with `az devops login`, which nobody can tell apart from outside. So Cela starts it told to look for none, and the owner's token stays where it is, for their own use.
- The text of a query of the logs is looked at only for what it calls that would take it out of them: `arg()`, `adx()`, `cluster()`, `externaldata()` and the like, which read every subscription, another cluster or an address of the web.
- What an exception changes is always written in the request, its resource group included, never taken from the terminal's defaults.

**Data Factory** is part of the Azure connection, since it is reached with the same CLI, session and subscription. Besides its reads, one request of Cela's own says why a run failed: a pipeline that calls another only says that something inside failed, so Cela follows each run into those it called, down to
the first error. It knows nothing of any one pipeline: what is particular to one, the agent keeps in its own repository.
What each activity was given and gave comes as Data Factory keeps it. An activity that asks a key vault for a secret has it there, unless whoever wrote the pipeline marked its output as secure.

**The images of a work item** are also a request of Cela's own, since an answer is text: it looks in the texts of the work item, in its comments and in what is attached, and leaves each image in a file for the agent to open. What is no image by its first bytes
never leaves the folder of the request, and what is attached with the name of another kind of file is not asked for. Only the organization of the connection is asked, by an address made again from the id of each one, since whoever writes in a work item chooses what is in it. What an image shows, Cela cannot know.

A Linux server, Azure DevOps and Jira have their own file and folder in the same shape. Azure DevOps and Jira
have no environment.

**Jira** is asked by its REST interface, with a search in JQL or with the address of what is wanted. Every request is a GET with no body, and no other way to ask is in the code. That alone is not enough, since some of Jira's addresses change
something with a GET, so only the interfaces whose GETs read are let through, by a list, and the few parameters of theirs that write something down are refused. Its token is the owner's, kept as a password is.

## Linux servers

A connection is one server, reached by SSH with the owner's user and key. SSH has no session that only reads, so what may run is a list, and the list is
the only barrier.

**The shell of the server never sees what the agent wrote.** The line is read on this machine: its words, the pipes, and `;`, `&&`, `||`, `2>/dev/null` and
`2>&1`, which are all that joins one command to another. Each command is checked against `reads.toml`, which says what it takes, and what it takes is a list too. Then
the line is written again, each word between single quotes, so there is nothing in it for a shell to run, put in its place or write. Only the `*`, the `?` and the `[ ]` of a path and the `~`
of the home folder are left for it, and only where the agent wrote them with no quotes. What a shell does besides, such as variables, loops, `$(...)` or `>`, is refused, saying what to write instead.

**A command is on the list** if it only reads with every option that the list gives it: each one was looked at in its manual and run on a real Linux. The value of an option never
goes to the server in a way in which its program could take it for one more option. `awk` and `sed` are
small languages that can also run commands and write: `sed` runs in its own mode that refuses both, and the programs of `awk` that could are refused. What runs something else, such as `xargs`, `bash` or `python`,
is not there, nor is `sudo`.

**A file with a secret** is known by its name: the list of the other types, and what a server has besides, such as `.ssh`, `airflow.cfg` or the history of a shell. It is looked at twice, on this machine as it was
written, and on the server once its `*` are read and its links are followed. A search through a folder leaves them out, and its answer says so. That they are there, whose they are and when they changed is not kept from anybody. Nor is a password written in the definition of a service, or inside a file with
another name, such as a log.

**The server is proven by its own key**, the one that the machine accepted when the owner first went there in a terminal. Cela asks nothing and accepts none by itself: with a server it does not know, or one whose key is another, it sends nothing and says
what the owner does. It reads no settings of SSH and offers no other key.

**What a command says besides its answer** comes with it, also when it went well: that some files could not be read, or that a log is not shown whole, is what tells half an answer from a whole one.

**What it costs the server** has a limit there, and not only here: each request gives way to the rest, ends there with all that it started 15 seconds before the time of the request is over, and brings 50 KB of answer at most.

**Airflow**, in a server that has it, is read by a program of Cela's own, which goes with the request and is not left on the server. It runs with the Python and the settings of Airflow's services, with every session of its database held to only reading by the
database itself. Through it go the reads of Airflow's own command line, which by itself writes a line in Airflow's audit log each time, and three that it does not have: which DAGs there are with how their last run went, the log of a task, and why a run failed. Nothing
that loads the code of the DAGs is on the list, and neither are the variables, the connections and the settings, which have passwords.

Starting or clearing a DAG will be an exception, when there are exceptions.

## No agent's name in what is sent

What goes to a database has no comment: some drivers run what is in one, and an agent's or a model's name in it would be
seen there. Oracle keeps its comments, since its hints go in them, and refuses one with such a name: refusing keeps what is shown equal to what ran. Programs introduce
themselves with their library's own default, never as Cela and never as another program.

## Runbooks

A runbook is a script of the owner's that does what no read can: it makes and fills tables of its own, in several steps, and may write a file. Cela does not try to understand it. **The owner reads it whole in the page and approves it, and Cela runs that and
nothing else**: the approval is the fingerprint of what they saw. It is a file beside the script, which anybody may write, since it is worth nothing until it is approved:

```toml
# rebuild-feed/runbook.toml
run = ["../.venv/Scripts/python.exe", "rebuild.py"]   # the program, by its path, and what follows it
files = ["rebuild.py", "sql/orders.sql", "../tools/token.py"]   # every file it uses, from this folder
seconds = 900   # how long it may take, from 30 to 3600. The last 5 are Cela's, to stop it and answer

[[option]]
name = "--feeds"
takes = "orders|returns"   # a regular expression that each value has to be, whole
most = 2   # how many values. One, if it is not said

[[option]]
name = "--dry-run"   # with no takes, it has no value
```

- **What is approved is every file on that list, the list itself and the program that starts it**, to the last byte. With any of them changed nothing runs, and the page shows them again to be approved. What is installed with the program, such as the packages of Python, is not looked at, nor is a file that the script itself names by its whole path.
- **It runs from a copy with those files and no other**, made of the same bytes whose fingerprint was looked at. So one that changes in between has no effect, one that is missing from the list is missed at once, and one that somebody leaves beside the script is not found by it. What it writes beside itself goes with the copy: what has
  to stay it writes elsewhere, by a whole path or from the home folder.
- **The agent gives only the options on the list**, each once, with values that fit. Neither a batch file, nor anything else that is not an `.exe`, nor a script out of its files is run, nor one written by its whole path, which would not be the one of the copy, alone or after a flag in its usual forms (`-f/x`, `--file=/x`). There may be others, so the owner reads the line of `run` before they approve it. Nor may its list have a file whose name says that it holds a secret.
- **Where it goes and how it signs in is the script's own matter**, as when the owner runs it by hand: so it may be of any system. The servers that are written in it are part of what is approved. Cela gives it no password and no token, and it signs in as whoever it finds, such as the session of `az login`. Of the variables of the terminal it has
  those that Windows, Python and a proxy need, and no other. A `.env` beside the script is not in the copy, since its name says that it holds a secret.
- **One at a time**, by whatever connection it is asked. It always has its own time, whatever `--seconds` says, since one that is stopped leaves its work halfway. What stops it stops what it started too, but for a program that the script itself cut loose from it. After one that was cut, the next does not run until the agent has been told.
- What it prints is its answer. A token of Azure in it is hidden, and so is the signature of an address of Azure Storage. Any other secret that the script printed would be given to the agent: that is for the owner to look at before they approve it.

## What an exception does not protect from

- An approved runbook does whatever its code does, with the owner's own permissions: Cela sees what it prints and how it ended, and nothing of what it did inside.
- `WHERE 1=1` is a WHERE. An allowed UPDATE can change a whole table.
- An allowed procedure does everything its code does, commits of its own included, and an allowed UPDATE fires the table's
  triggers.
- A command nobody reviewed may return a secret that Cela does not recognise.
- Where the login can write, the check is the only barrier. IBM i and Snowflake do not undo everything a rollback
  undoes elsewhere. A login that only reads is the real protection; the page says when it is unknown.

## What a read does not protect from

A login that only reads is what holds against most of these. **Test** says when it is not one.

- **Any database**: the check looks at the text. A view, a function or a synonym made there does what it does, with that login: one over another server reads it, though it is not on the list. What other sessions run is read whole, and so is the code of a procedure: a password that somebody wrote there is read like the rest. A heavy read weighs on the
  server like the owner's own would, until its time ends.
- **Azure SQL**: a serverless database that is paused wakes up when it is read, which costs, and its first request may fail meanwhile.
- **Oracle**: a function may write in a transaction apart, whatever the session is. AWR, ASH and the reports of SQL Monitor are packs that Oracle charges for, and it writes down that they were used: where they are not paid for, the agent has to be told not to read them.
- **PostgreSQL**: a function that opens another server by itself, with `dblink`, may write there. The settings that may have a password are looked at before they are read, but one written in a way that Cela does not know is read.
- **IBM i**: most logins can change data, and what holds is the check and the driver, which looks at the first word of the statement. What a function writes with `COMMIT(*NONE)` stays. IBM's driver looks at who signed the certificate, and not at its name.
- **MongoDB**: it has no session that only reads. A login that may read the log of the replica set sees every change of late, the hash of a new password among them.
- **Azure**: what is asked for by its own name, such as a workspace of logs, carries no subscription, and the directory is the whole tenant's: a connection of dev can read what is of prod there, if the account can. `ad app show` and `ad app list` give the first three characters of each password of an application. A password written in plain text where Azure keeps no secrets, or in a log, is read like any other text.
- **Azure DevOps**: the organization is read whole, as far as the account can. A variable that is not marked as secret, a file whose name does not say that it has a password, or a run's log, is read like any other text.
- **Data Factory**: what a pipeline passes in the clear is seen. It keeps its runs for 45 days. A run that succeeded and loaded nothing says so only in what its activities returned.
- **Jira**: the agent reads what the owner of the token reads. A text in a ticket is written by anybody, and may try to tell the agent what to do.
- **Linux**: a password inside a file whose name does not say so, such as a log, the unit of a service or the arguments of a process, is read. What is asked runs with what the owner's user may do.
