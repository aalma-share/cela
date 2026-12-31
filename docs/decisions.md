# Cela: decisions

<!-- An entry goes here only when the choice passes both tests:
1. Undoing it would cost real work: a platform, a language, a data store, how the
   components talk, how it is deployed, a table's schema.
2. Someone will later need the reason, so they do not reopen the choice or undo it
   by mistake.
Everything else (a name, how a module or a query is written, what the code already
shows) lives in the change and its report.
Each entry: a title and at most three short lines. Newest last. Numbers are never
reused; a replaced entry stays, with "Replaced by N." under its title. -->

## 1. Python, plain code, no framework

- **Why**: one maintainer, who has to be able to read and fix all of it; the machines have Python 3.12 to 3.14 and no administrator rights.
- **Rejected**: a compiled language such as Rust, because it would have to be built for each machine, and is harder to read and fix.

## 2. The agent and Cela on the same machine, with no lock on the agent

- **Why**: there is nothing to carry between machines, and one tool serves every system.
- **Accepted**: the agent has a terminal as the same Windows user and could go round Cela. A lock on the agent was looked at and dropped for being too restrictive. A login that only reads is the real protection.
- **Rejected**: products that cover databases only, because a second tool would be needed for the rest; those that need a server.

## 3. One command that does the work and ends

- **Why**: nothing to keep open, several requests at once, and any harness or script can run a command.
- **Rejected**: a worker always open that takes requests from a folder, because it has to be started after each reboot and a slow request holds the rest; an MCP server, because scripts are left out and each harness is configured apart. One can be added on top later.

## 4. Read-only by default; a change is an exception on one connection

- **Why**: each exception has one narrow shape, checked by code written and tested for it; anything outside the shape is refused.
- **Rejected**: blocked, ask and allowed states per command, to keep it simple.

## 5. A local web page on 127.0.0.1, apart from the command

- **Why**: Python's own web server and HTML with no library. The command never uses it; both share the files.
- **Rejected**: a desktop window, because it added a heavy dependency.

## 6. Config in TOML files by type of system, one per database engine

- **Why**: each engine has its own commands; SQL Server and Azure SQL are two types. Config lives only on the machine that uses it, never in a repository.
- **Rejected**: one single file, and one file per environment.

## 7. The owner's own Azure session

- **Why**: the owner works on the same machine and would sign in twice. Cela names the subscription in every command and refuses while any other account is signed in, since `az rest`, `az ad` and Azure DevOps use whichever is signed in.
- **Rejected**: a session apart for each connection.

## 8. One driver per type of system, the maker's own, installed from the page

- **Why**: one exact version each, checked by its fingerprint, with no administrator; encrypted by default and lowered only per connection. Which and why: [connections.md](connections.md).

## 9. A connection to a Linux server by SSH, with its Airflow inside

- **Why**: what is reached is the machine, and Airflow is one of the things in it: its logs, its services and its disk are read with the same key. A closed list of commands is the barrier, since SSH has no session that only reads.
- **Rejected**: a type of its own for Airflow; a free terminal; Airflow's REST interface, which needs a user and a password of Airflow's and says nothing of the machine.

## 10. MongoDB is asked with one command in JSON

- **Why**: what is checked is exactly what is sent.
- **Rejected**: the language of `mongosh`, which is a whole language of programming: what would be checked is a program.

## 11. One public repository, where Cela is made and from where it is installed

- **Why**: any machine installs and updates with no key, and whoever develops it has everything it takes in one place.
- **Accepted**: whatever reaches it stays, so nothing private is ever written in it, and each push is looked at first.
- **Rejected**: a private repository to make it and a public one with a copy of each version, because two have to be kept in step.

## 12. An update is the install line again, with no button in the page

Replaced by 13.

- **Why**: installing and updating are the same code, and the page does not have to put another version in its own place. The owner pastes one line in the place of one click.

## 13. An update is `cela update`, with no button in the page

- **Why**: one word to remember in the place of a line to look for. Installing and updating are still the same code, and the page does not have to put another version in its own place.
- **Rejected**: that the command runs the install line itself. On the test machine Windows' antivirus stopped a PowerShell that a program had started with that line, as if it was an attack.

## 14. What takes several steps and writes is a script that the owner approved, by its fingerprint

- **What is approved**: its files and its program. Where it goes and how it signs in is written in them, as the owner read it.
- **Why**: the owner can read a script once, and Cela can prove that it is still the same. To read SQL of many statements and tell what each one writes would be large, and in doubt it would refuse.
- **Accepted**: it runs with the owner's permissions, and Cela does not see what it does inside.
- **Rejected**: temporary tables and several statements in the read check; a procedure in the database for each one, which has to be deployed to production; and, after 0.19.0 had it, that a runbook works with a connection of Cela, which gives it the server and the database: each script had to be changed for Cela, and it could only be of Azure SQL.

## 15. The page changes the permissions of the agent in a repository, by the owner's click

- **Why**: which programs go round Cela depends on the connections of each machine, so no text to paste fits all. Seen beside them, the owner knows what is blocked. It is no lock (see 2): it writes the harness's own rules, which they could write by hand.
- **Accepted**: Cela changes one file of another program and knows one harness; and what follows from the connections of one machine goes in a file that every copy of the repository gets.
- **Rejected**: denials fixed in the README or written by the install, the same for everybody; lines to copy by hand, since one comma less leaves the file with no rule at all; and the owner's personal file, which counts in every repository, also in those that nobody named.
