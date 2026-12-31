# Changes

What each published version brings, the newest first. The page shows it before an update. What comes next is written under `## Next`.

## 0.19.4

- **Agent is easier to understand**. It begins with your connections: beside each type, the command that Cela replaces, such as `az` for Azure, whether the agent can still run it, and a button to block it, or all of them at once. The commands of Cela that only you should run are apart. All the rules of `settings.json` come after, each in words beside how the file writes it, and **Original file** shows the whole file. Every text of the section, and of each change before you save it, is written again.

## 0.19.3

- **Agent shows the whole file**: **See the file**, beside its path, opens the repository's `settings.json` as it is on the disk, only to read it. It says too which folder to add: only the one where you open the agent.

## 0.19.2

- **Agent, a new section of the page**: name the folder of a repository, and it shows what the agent may do there by itself, as its `.claude/settings.json` says: what is blocked, what it asks you, and what runs without asking. It says whether the agent can go round Cela with a program such as `az`, `sqlcmd` or `ssh`, for the types of system that you have connections of, and a button blocks it. You add any other command to each list, and remove any rule. You see each change before it is saved, nothing else of the file changes, and the commit is yours. It is for Claude Code and the Claude agent of VS Code.
- **The first connection of a type offers to block** the programs that reach the same without Cela, in each repository that you named.

## 0.19.1

- **A runbook is only its script**: it no longer works with a connection of Azure SQL, nor is it given a server and a database in variables. The script itself says where it goes and signs in, such as with your `az login`, so it may be of any system. It has only the files on its list, and of the variables of your terminal only those of Windows, Python and the proxy. One that you had approved has to be approved once more, and `cela back` to 0.19.0 would not read it after that.
- **A runbook says What it does**, with an example of its own, in place of What is in it.

## 0.19.0

- **Runbook, a new type of connection**: a script of yours that the agent may start, for what takes several steps or writes, which no read can do. A small file beside the script says what it runs, its files, its options and its time. You read all of it in the page and press **Approve**, and it runs only while every one of those files, and the database that it works with, are as you approved them. It always has its own time, from 30 seconds to an hour. The agent gives only the options that it has, with values that fit. It works with one of your Azure SQL connections, which goes on only reading for all the rest, and signs in with your own `az login`. The activity has the exact command, what it printed and how it ended, but not what it did inside.

## 0.18.0

- **Charts, in Activity**: how many requests there were each day and how they ended, why Cela refused and why something failed, which types and which connections are asked the most, and how long each one takes, against the days before. A click on a type, a connection or a reason shows its requests. They are drawn from what was already written, so those of before are in them too. They count what the agent asked of a system, and neither your tests nor `cela list`.
- **`cela page` opens on Activity.** Without a connection yet, or with a mistake in one of their files, it opens on the connections.

## 0.17.0

- **`cela update` brings the newest version**, in any terminal, with no line to look for. It says so if there is none newer, and if anything fails the version in use stays. The install line is still what installs Cela for the first time, and what puts back a file that was changed. In the permissions of the agent, `cela update` goes with `cela back` among what it does not run: the README has them.

## 0.16.3

- **Ran here is whole and word for word, with no note of Cela's in it**, in every type of connection. Of a Linux server it said in short what goes with the commands, with two notes among them that were never sent; now it is all that the server was given. Jira's GET has all of its headers, and the look at whether a database answers with encryption is each call as it was made.

## 0.16.2

- **Ran here says what this machine really ran, in every type of connection**, and no longer what the agent asked for said again: the whole `ssh` with what the server was given, the Azure CLI with the program that starts it, each call to the driver of a database and each statement sent to it, and each GET to Jira. Only a password or a token is not there: it says `***`. The install of a driver says its commands too. A request of before this version shows what was written of it then, or that it was not.

## 0.16.1

- **A Linux server answers the agent too, and not only the Test of the page**: some programs of agents start their commands without a part of Windows' settings that its `ssh` needs, and it ended at once with no word.

## 0.16.0

- **Duplicate** a connection: the form opens with what the other one has, for you to change what is different. The environment is left for you to choose, and its exceptions are not copied. A password is of a server and a user, so it is asked for again only if one of them changes.
- **A Linux server is any Linux server**: its **Test** no longer looks for an Airflow, and its form no longer speaks of it. Where there is one, the agent reads it as before.

## 0.15.0

It is newer than 1.0.2: the number went back because Cela is still at its beginning. A machine with 1.0.2 is not told of it by its page, and the install line brings it as ever.

- **The agent sees the images of a work item of Azure DevOps**: those pasted in its texts and its comments, and those attached. It asks with `boards work-item images --id <id>`, and Cela leaves each one in a file for it to open, out of the folder `cela`, and deletes it once a day has passed. Only PNG, JPEG, GIF and WebP, by what each file has inside: up to 20, of up to 10 MB each. Any other file that somebody attached still does not come. The permissions of the README have a new line, so that the agent opens them without a question.
- **Cela looks that its own files are the ones that were published**: once an hour when it is used, and each time the page opens. If one was edited, damaged, added or lost, it runs nothing and says so, in the page too. The install line puts them back, with the page open or not. Your connections, exceptions, passwords and activity do not count, and stay.
- **Username** is what every form calls it now: it was Login, SQL login or User. Only the words change: the connections stay as they are.

**What was published as 1.0.0, 1.0.1 and 1.0.2**, and is in it too:

- **Purpose is gone** from the form and from `cela list`: it only repeated what **What is in it** says better, in your own words. A connection that has one goes on working, and loses it the next time it is saved.
- **An Azure SQL connection no longer needs its subscription.** Leave it empty: its server, its database and your account are enough. Only an account that is in several tenants has to give one, any of the right tenant.
- **Adding a connection of Azure SQL asks Azure nothing until you choose a subscription**, and then only for the databases of that one. Before, it went through every subscription that `az login` sees.
- **Cancel stops the look**, and so does leaving it or closing the page, which also stops a test. An installation of a driver goes to its end.
- The type **Network check** is gone: the agent is on the same machine and can try a host by itself. A connection of that type is passed over, and the page says which file can be deleted.
- `cela ask` does the work and ends: nothing is left running, and there is nothing to configure but the connections. Several requests run at the same time, and a slow one holds nobody.
- **It only reads**: SQL Server, Azure SQL, Oracle, Db2, IBM i, PostgreSQL, MongoDB, Azure with its Data Factory, Azure DevOps, Jira, and Linux servers with their Airflow.
- A request ends by itself after 100 seconds, before the program of the agent cuts it. With `--seconds 300` it has up to 5 minutes. One that is cut halfway leaves nothing running, and the next request writes how it ended.
- **SQL goes in a file**, and so does a command of MongoDB: `cela ask dw-dev --file query.sql`. The other systems take what is asked after the connection, or in a file, which is needed if it has any of `& | < > ^ %` or `"`.
- A read of a database brings 200 rows, or up to 5,000 with `--rows`, however wide they are. A statement may have up to 1 MB.
- `--file` takes no file whose name says that it holds a secret, nor one of another machine. A file with such a name in a repository of Azure DevOps does not come either.
- **It is installed with one line in PowerShell**, with no administrator, and the same line brings a newer version. The page says when there is one and what it brings. On a machine that does not reach GitHub, one file carried by hand does the same.
