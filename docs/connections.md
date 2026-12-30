# Cela: how each type of system is reached

One way per type of system, the same for every connection of that type. This page says which and why; the exact
version in use is in the type's own folder and in the page, under "Drivers".

## The rules, for every type

1. **The maker's own driver,** or the one its maker names when it makes none. None that copies a protocol from outside, none
   abandoned, and no file taken from another program's folder.
2. **Installed without an administrator,** from its official place, at one exact version whose fingerprint (SHA-256) is in
   Cela's code. A file that differs by one byte is not installed.
3. **Encrypted, and the server's certificate checked,** unless the owner says otherwise on that one connection.
4. **A password does not travel in the clear.** Where that cannot be shown for a server, the connection is refused, and no setting allows it.
5. **A person's own sign-in before a password,** where the system has one: Entra, the browser, Windows. A password that must exist is kept by Windows
   Credential Manager, never in a file nor in an environment variable.
6. **It asks for read-only** where the system has it, on top of Cela's own check. Only a request that matches one of the
   connection's allowed exceptions goes without it, and only that request.

## Databases

| Type | Driver | Made by | Signs in with | Encryption | Reads only, besides the check |
|---|---|---|---|---|---|
| SQL Server | `mssql-python`, which brings ODBC Driver 18 inside | Microsoft | The Windows session where the server takes it; if not, a SQL login | `Encrypt=yes`, certificate checked, usually of the company's own authority | Never commits: always rolled back |
| Azure SQL | The same, installed once for both | Microsoft | Entra, with the owner's own `az` session. Never a password | Always, and its certificate, of a public authority, always checked: there is nothing to turn down | The same |
| Oracle, 12.1 and later | `oracledb`, thin mode: no Oracle client | Oracle | User and password | TLS (`tcps`), the server's name checked | `SET TRANSACTION READ ONLY` |
| Db2 for Linux, UNIX and Windows | `ibm_db`, which brings IBM's client inside | IBM | User and password | `SECURITY=SSL` with the server's certificate | Never commits |
| IBM i (AS/400) | JT400 (JTOpen), on a Java of Cela's own that Python calls through `JPype1` | IBM | User and password | `secure=true` | `access=read only`, read back, in a transaction that is always undone |
| PostgreSQL | `psycopg` 3 with `psycopg-binary`, which brings `libpq` inside | The Psycopg project, on PostgreSQL's own library | User and password | `sslmode=verify-full` | A transaction that only reads, read back, and always undone |
| MongoDB, 4.4 and later | `pymongo`, with `dnspython` for the address of a cluster of Atlas | MongoDB; `dnspython` is of its own project | User and password, by SCRAM | `tls=true`, with the server's certificate and its name checked | Nothing: MongoDB has no session that only reads. The lists of what is let through are the only barrier of Cela's |
| Snowflake, planned | `snowflake-connector-python` | Snowflake | The browser, with the company's sign-in (`OAUTH_AUTHORIZATION_CODE`), kept by Credential Manager so that it does not open at every request. That needs version 5.3.0 or later: before, Windows refused the long ones | Always, by HTTPS | Never commits, with one fixed role |

**SQL Server and Azure SQL are two types,** each with its file, its form and its line in the page, because what the owner fills in is different: who signs in,
whose certificate it is and whether encryption can be missing. They share the driver and the check of what may run, so no rule is written twice.

Later, when they are needed: SAP HANA `hdbcli`, BigQuery `google-cloud-bigquery`, each by its maker.

## The rest

| Type | How | Signs in with |
|---|---|---|
| Azure, with Data Factory in it, and Azure DevOps | Azure CLI, already on the machine. Data Factory and Azure DevOps need its extension | The owner's own session, from `az login`. Cela names the subscription and refuses if any other account is signed in. No personal token |
| A Linux server, with the Airflow in it if it has one | Windows' own `ssh`, and a list of commands that only read | The owner's SSH key, from where it is. Only a server that the machine already knows by its own key |
| A runbook | The program that its own file names, such as a Python with its driver | By itself, with the owner's session of `az login`. Cela looks first that it is the account of the Azure SQL connection that it works with, and gives it no password and no token |
| Jira | Its REST interface, by HTTPS, with Python's own library. Only the one of the company's own (Data Center, 8.14 or later) | A personal token, kept by Credential Manager |

## When a server does not offer encryption

Not every server has it set up. So each connection says how it is, and the page shows
it beside its state:

| `encryption` | What it means |
|---|---|
| `checked` (what a new one has, and the only one on Azure SQL and Snowflake) | Encrypted, and the server proves who it is |
| `unchecked` | Encrypted, but the server's certificate is not checked: someone in the middle could pass for it |
| `none` | What is read travels in the clear inside the company's network. The password still does not |

**What each driver is told.** Not every driver can do the three, and the form only offers what its driver can:

| Type | `checked` | `unchecked` | `none` |
|---|---|---|---|
| SQL Server | `Encrypt=yes;TrustServerCertificate=no` | `TrustServerCertificate=yes` | `Encrypt=no` |
| Oracle | `tcps`, with the server's name compared | `tcps`, with an `ssl_context` that does not check | `tcp` |
| PostgreSQL | `sslmode=verify-full` | `sslmode=require`, and the password only as SCRAM or MD5: another could pass for the server, and would be given one in the clear | `sslmode=disable` |
| Db2 | `SECURITY=SSL`, the authority's file and `SSLClientHostnameValidation=Basic`, written out because in 11.5 it comes off | Not offered | No `SECURITY` |
| MongoDB | `tls=true` | `tlsAllowInvalidCertificates=true` | `tls=false` |
| IBM i | `secure=true`. The driver checks who signed the certificate but does not compare the server's name, and the page says so | Not offered | `secure=false` |

"Test" uses the choice the connection has, which is `checked` unless the owner changes it. If it fails because of the encryption, it says so and nothing changes:
going down is the owner's, on that connection, with a notice of what it exposes.

**The password with `none`:**

| Type | What protects it |
|---|---|
| SQL Server | The sign-in is always encrypted, even when the rest is not (Microsoft's documentation). But with no certificate checked, here and with `unchecked`, another could pass for the server and be given the password: the Windows session is better there |
| Oracle | The password is always encrypted before it is sent (Oracle's documentation) |
| IBM i | Without `secure=true` the driver encrypts only the password (JTOpen's documentation) |
| PostgreSQL | `require_auth=scram-sha-256`: the driver refuses a server that asks for it any other way. It needs `libpq` 16 or later |
| MongoDB | The driver only signs in by SCRAM: it proves that it has the password, and does not send it. The same with `unchecked` |
| Db2 | `AUTHENTICATION=SERVER_ENCRYPT`, if the server takes it. IBM calls it deprecated, so encryption of the whole connection is the one to ask for |

**Whose certificates are trusted:** the ones Windows trusts, plus the company's own authority, which the owner installs for their user. SQL Server's and Oracle's drivers read Windows' list by
themselves and Java can be told to; Db2, PostgreSQL and MongoDB take a file, which Cela writes from that same list for each request. A server that signs its own certificate is trusted by installing that certificate.

## What was left out

| Option | Why not |
|---|---|
| `pyodbc` with Microsoft's ODBC Driver 18 | Both are good, but the ODBC driver's installer asks for an administrator. It is Microsoft's same driver that `mssql-python` brings |
| `pymssql`, `python-tds` | Not Microsoft's: they speak its protocol from outside |
| JDBC for everything, as DBeaver does | It needs Java for all of them and a bridge to Python; the usual one, `jaydebeapi`, has had no version since 2020 |
| DBeaver's own drivers and passwords | They break when DBeaver is moved or updated, and its file of passwords is encrypted with a key that is public, as its documentation says |
| IBM i by ODBC | IBM's documentation names it for Python, but it is registered for the whole machine, which points to an administrator |
| IBM i by `ibm_db` | It needs a Db2 Connect licence |
| IBM i by Mapepire | It needs a service installed on the IBM i itself |
| Oracle's thick mode | Only for a server older than 12.1 or one that demands Oracle's own network encryption. It is added the day one appears |

## The drivers: which, missing or installed

- A new Cela has none of them. Each type's folder says its driver: name, version, maker, licence, size, where it comes from and the fingerprint of every file.
- **The page** has "Drivers", one line per type: the driver, its version, its maker, how it signs in, and whether it is installed. A new connection of a type
  whose driver is missing says so and offers "Install", and so does its "Test".
- **Install** is DBeaver's button in how it feels: a connection asks for its driver and a button brings it. It shows what will be downloaded, from where and how much, and
  does it once the owner says yes: for a Python driver, `pip install --isolated --index-url https://pypi.org/simple --require-hashes --only-binary :all: --no-deps --no-cache-dir`, with `PIP_CONFIG_FILE` pointing to nothing, so that no setting of the machine or of the user adds or changes an address; for IBM i also the JT400 file from Maven Central and Java from Eclipse
  Temurin, as a folder that is unpacked. Then it loads the driver once to see that it works.
- What it does not have from DBeaver: a box to change the address, a list of versions to choose, "the latest", or adding a file by hand.
- Each goes in a folder of its own, `cela/drivers/<driver>/<version>-<the beginning of its list's fingerprint>/`, with its `.venv`, so two drivers never fight over a library. The process that runs a request uses its driver's folder and no other, and SQL Server and Azure SQL use the same one.
- **Only the owner installs.** A request to a connection whose driver is missing is refused saying so; the agent has no way to ask for an installation.
- **A new version of a driver** comes only inside an update of Cela, once it has been public for two weeks: a poisoned package is usually found in days. The page offers to install it, and if it
  fails nothing changes. The one before is never deleted, to be able to go back.
- A network that inspects HTTPS needs nothing turned off: `pip` uses Windows' own list of authorities from its version 24.2. Python 3.12.10 brings 25.0.1; with an older one the install fails, and Python is updated.

## How Cela knows that a file is the official one

1. **The address is in Cela's code.** It is not searched for, the page cannot change it and neither can the agent.
2. **The name is the one the maker gives on its own page.** A false driver usually has a name that looks like the real one.

   | Package | Comes from | The page that names it |
   |---|---|---|
   | `mssql-python` and `mssql-python-odbc` | pypi.org | Microsoft Learn, "Install mssql-python" |
   | `oracledb` | pypi.org | oracle.github.io/python-oracledb |
   | `ibm_db` | pypi.org | IBM's documentation of Db2, "Python" |
   | `psycopg` and `psycopg-binary` | pypi.org | PostgreSQL's catalogue of drivers |
   | `pymongo` | pypi.org | MongoDB's documentation, "PyMongo" |
   | `dnspython` | pypi.org | The same: it is what `pymongo` asks for to reach Atlas |
   | `snowflake-connector-python` | pypi.org | Snowflake's documentation, "Installing the Python Connector" |
   | JT400 | repo1.maven.org (Maven Central) | github.com/IBM/JTOpen |
   | Java (Temurin) | github.com/adoptium | adoptium.net, of the Eclipse Foundation |
   | `JPype1` | pypi.org | github.com/jpype-project/jpype |

3. **The fingerprint was taken before, and from another network.** When a version is reviewed, on the machine where Cela is made, the fingerprint of each file, its dependencies included, is written in Cela's
   code. The machine that installs it calculates it again before unpacking anything. If it is not the same, the file is deleted, nothing is installed and the page says which one it was. A false copy,
   a changed download or a network that alters it all end there.
4. **Nothing else comes in.** Only what is in the list is installed, and nothing that would have to be built on the machine. What a driver asks for and Cela does not use stays out:
   `mssql-python` asks for `azure-identity` and `mssql-python-rs`, with a dozen packages behind them, for its own sign-in to Azure, bulk copy and async. Only it and `mssql-python-odbc` are brought.

**What this does not prove:** that the maker never publishes something bad. The fingerprint says "it is the same file that was reviewed", not "it is harmless". That is what the two weeks are for.
PyPI can hold a signed proof of which project built a file, but when they were reviewed the files of Microsoft, Oracle, IBM, Psycopg and Snowflake had none; only `JPype1` did. JT400 and Temurin are signed,
and their signature is checked when the fingerprint is taken.

## What was proven on the test machine

On a Windows 11 with nothing else in it, with a standard account and no administrator:

- **SQL Server**: `mssql-python` 1.19.0 installs from PyPI in 6 seconds, in 13 MB. Against a SQL Server 2022: the Windows session and a SQL login with its kept password, the three
  encryptions, a certificate that is not trusted and one of another name refused, a linked server, every type of value, every procedure on the list, the time limit, and a DELETE and a CREATE sent
  past the check on purpose, which left nothing.
- **Db2**: `ibm_db` 3.4.0 installs from PyPI, in 85 MB, and loads with no administrator. Against a Db2 11.5 on Linux: the password encrypted on a port in the clear, and the refusal of a server that only takes it as
  it is; an encrypted port, with a certificate that is trusted and one of another name refused; every type of value; the time limit; and a DELETE, an INSERT and an UPDATE inside a read sent past the check on purpose, which
  left nothing. The driver writes its own log in `C:\ProgramData\IBM\DB2`, outside `cela`.
- **PostgreSQL**: `psycopg` 3.3.10 installs from PyPI, in 9 MB, with a `libpq` 18.4 inside. Against a PostgreSQL 18.4, one server with encryption and one with none: the three encryptions, a certificate that is not trusted and one of another
  name refused; a server that asks for the password as it is does not get it; what other programs leave in the environment changes nothing; every type of value; the time limit; and functions that write, which the server refused for being in a transaction that only reads.
- **MongoDB**: `pymongo` 4.20.2 installs from PyPI in 11 seconds, in 8 MB, with no administrator. Against a replica set of three MongoDB 8.2, a sharded cluster of 7.0, a 4.4 and one with no logins: the three encryptions, a certificate that is not trusted and one of another name refused, the wrong encryption both ways,
  a login of another database, the reads of each kind, every type of value, and the limits of rows and of size; and a 4.2 refused for being too old. The time limit, members of the set that are down and an insert sent past the check with a login that only reads, which the server refused, were tried from another machine.
- **IBM i**: JT400 21.0.7 from Maven Central, its Java from Eclipse Temurin and `JPype1` 1.8.1 from PyPI install in 6 seconds, in 66 MB, with no administrator, and nothing changes in Windows. Java starts with no window, and trusts whom Windows trusts: against a server that only speaks the encryption, a certificate that is trusted gets through
  and another is refused. There is no IBM i to test with, so what reads was tried over another database of Java: every type of value, the limits of rows and of size, and the time limit.
- **Oracle**: `oracledb` 26.2.0 installs from PyPI in 8 seconds, in 19 MB. Against an Oracle 21c XE: a service and a SID; with no encryption and with the three choices, a certificate of another name refused; every type of value;
  the code of a table, a view and a package; a database link on the list and one that is not; the time limit; and changes sent past the check on purpose, which the database refused for being in a transaction that only reads.
