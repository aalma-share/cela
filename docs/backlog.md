# Cela: backlog

What waits. Each one gets the owner's word, and its design reviewed, before it is built.

## The agent asks what a connection can do

Today `cela list` says each connection, what it may change and how to ask it, and a refusal says why. What a type reads, the agent finds out by
trying. **Proposed**: one more thing to ask, of one connection: what it reads, how, with examples, and for Azure a search by words.

## An MCP server on top of the command

For a harness where tools are easier to allow than commands. It would only call the command.

## The look for what to add

- Reloading the page while it looks leaves the look running until it ends by itself, and another one has to wait for it.
- The list of subscriptions has no filter. With very many, the browser's own search (Ctrl+F) finds one.

## Later, with a design of its own

- **What is inside a storage account:** the lists of containers, blobs, files, queues and tables. Without `--auth-mode login`
  the Azure CLI takes the account's key by itself, so that option would have to be there, as a fixed `--query` is for others, and its
  code followed by hand. The same for what is inside Synapse and Batch, which have no such option.
- **The reads of a newer Azure CLI.** The list is of 2.88.0 and 2.92.0. A command that a later version adds is refused until the review is done again.
- **Commands of Azure that nobody reviewed,** as the exact command with its exact options and a warning, never one known to return a
  secret.
- **Runbooks with a connection that has a password,** such as SQL Server's own login or IBM i: the script would have to be given it.
- **Databricks** and **Cloud Composer,** each by its REST interface with a sign-in of the person; **SAP HANA and BigQuery,** each by its maker's driver.

## To be proven on a real system

What a test machine with invented data cannot show. Each one is answered before its type counts as proven for real:

- That the machine reaches PyPI and, for IBM i, Maven Central and Eclipse Temurin's download, also through a company's proxy.
- That a company's own policy lets `cela.exe` and the drivers load with no administrator.
- That each driver accepts a company authority installed only for the user.
- What each server offers: encryption or not, and, for Oracle, its version and whether it demands Oracle's own network encryption.
- **IBM i**: it signs in and reads on a real one. What is left is what only one can show: the sign-in with encryption, that the driver keeps its session to reads that save nothing, what is undone at the end, that a read that takes too long stops there too, and how a number that is none comes.
- **Db2 and IBM i**: that the driver gives a value of over 1 MB whole, beside its `LENGTH`: Cela would not know of a cut of theirs. Those of SQL Server, Oracle and PostgreSQL do.
- **Db2**: that the server takes the password encrypted. One that takes it only as it is, is reached only by an encrypted port.
- **MongoDB**: a cluster of Atlas, its address `mongodb+srv://` and what only Atlas has.
- **Jira**: that it has personal tokens, and answers as its documentation says.
- **Runbooks**: that the owner's own one signs in, ends in its time and leaves the same file as without Cela.
- **Azure SQL**: which of SQL Server's `sp_…` procedures it has.
- **Azure DevOps**: that the images of a comment and those attached to a work item come. Those of its description do, and the harness opens them.
- **Azure DevOps**: that a variable marked as secret comes empty in a pipeline and in a release too. Microsoft says it only of a group of variables.
- **Linux**: it signs in to a real one, and finds the Airflow of one that has it. Why a run failed is read there too. What is left is that the DAGs and the log of a task are, and that one in a folder of the user is found too. One that `pip` put in a path with a space is not found.
- **Snowflake**: that its sign-in, kept by one request, serves the next one.
- **The logs of Azure**: how the service itself reads the rarest ways of writing a query, since the check of what a query calls was made by the documentation.
- What each driver writes outside `cela`, such as a cache or a log of its own, and that it can be pointed inside.
- The terms of use of the client that IBM puts inside `ibm_db`.

### Reads of Azure that may bring a secret

What neither Microsoft's documentation nor the source of the Azure CLI settles. Each question below asks for the type of a value and never for the value, so it must answer only `null`, or nothing. Any other word means that the command returns a secret, and it goes off the list with the ones beside it.
A `--query` with any of `& | < > ^ %` or `"` goes in a file.

| Command | `--query` | Goes off with it |
|---|---|---|
| `functionapp config show`, of an app with a share mounted | `azureStorageAccounts.*.type(accessKey)` | `webapp config show` |
| `functionapp show` and `webapp show` | `siteConfig.[type(appSettings),type(connectionStrings),type(machineKey)]` | — |
| `apim show` | `hostnameConfigurations[].type(certificatePassword)` | `apim list` |
| `containerapp env list` | `[].properties.[type(appLogsConfiguration.logAnalyticsConfiguration.sharedKey),type(daprAIInstrumentationKey),type(daprAIConnectionString)]` | `containerapp env show` |
| `cognitiveservices account list` | `[].properties.[type(apiProperties.qnaAzureSearchEndpointKey),type(apiProperties.eventHubConnectionString),type(migrationToken)]` | `cognitiveservices account list-deleted` and `show-deleted` |
| `resource show`, of an AI service's connection | `type(properties.credentials)` | `cognitiveservices account … connection` |

Two ask for names and must answer `[]`, since a name means that an address comes with what signs it: `eventgrid event-subscription list` of a topic with a webhook, with `[?contains(destination.endpointUrl || '', '?')].name`; and `disk list`, with `[?contains(creationData.sourceUri || '', '?')].name`, with which go `disk show` and `snapshot list` and `show`.
