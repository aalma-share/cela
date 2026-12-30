"""What may be asked of Azure DevOps: its commands, and the addresses of `az rest`.

Everything here is a list of what is allowed, and what is missing is refused. The
commands are in reads.toml, which says how each one came to be there, and those that
were looked at and left out in left-out.toml.
"""

from pathlib import Path

from systems.azure.arguments import read_lists

HOST = "dev.azure.com"
# Whose token `az rest` needs: Microsoft's own id of Azure DevOps, the same everywhere.
AUDIENCE = "499b84ac-1321-427f-aa17-267ca6975798"
# With the session ended, it answers with an error and not with a page to sign in.
NO_PAGE = ("X-TFS-FedAuthRedirect", "Suppress")


# `az rest` says its organization in the address, and the rest in --organization.
LISTS = read_lists(
    Path(__file__).parent,
    lambda name: "" if name == "rest" else "--org/--organization",
)
# Not of the CLI but of Cela, in images.py.
IMAGES = "boards work-item images"
# The extension puts these in an address with no code for what ends it.
BRANCHES = {"--source-branch", "--target-branch"}

_REPOSITORY = "git/repositories/*"
_PULL_REQUEST = f"{_REPOSITORY}/pullrequests/*"
# What `az rest` may read: what follows _apis/ in an address, in small letters, with an
# * for a name or an id. Left out, with whatever else is not here: a file by git's id
# (blobs, trees), which has no name to look at; what people attached, of which only
# the images come, by a request of Cela's own; the artifacts of a run, with the link
# that downloads them; service connections, groups of variables, secure files and hooks.
ADDRESSES = {
    *("projects", "projects/*", "projects/*/teams", "projects/*/teams/*"),
    *("projects/*/teams/*/members", "teams"),
    *("git/repositories", _REPOSITORY, "git/pullrequests", "git/pullrequests/*"),
    *(
        f"{_REPOSITORY}/{one}"
        for one in (
            *("annotatedtags/*", "commits", "commits/*", "commits/*/changes"),
            *("commits/*/statuses", "diffs/commits", "items", "pullrequests"),
            *("pushes", "pushes/*", "refs", "stats/branches"),
        )
    ),
    _PULL_REQUEST,
    *(
        f"{_PULL_REQUEST}/{one}"
        for one in (
            *("commits", "iterations", "iterations/*", "iterations/*/changes"),
            *("iterations/*/commits", "iterations/*/statuses", "labels", "reviewers"),
            *("statuses", "threads", "threads/*", "threads/*/comments"),
            *("threads/*/comments/*", "workitems"),
        )
    ),
    *("policy/configurations", "policy/configurations/*", "policy/evaluations"),
    *("policy/types", "git/policy/configurations"),
    *("wit/workitems", "wit/workitems/*", "wit/workitems/*/comments"),
    *("wit/workitems/*/revisions", "wit/workitems/*/revisions/*"),
    *("wit/workitems/*/updates", "wit/workitems/*/updates/*"),
    *("wit/classificationnodes", "wit/classificationnodes/*", "wit/fields"),
    *("wit/fields/*", "wit/queries", "wit/queries/*", "wit/tags", "wit/wiql/*"),
    *("wit/workitemrelationtypes", "wit/workitemtypes", "wit/workitemtypes/*"),
    *("wit/workitemtypes/*/fields", "wit/workitemtypes/*/states"),
    *("work/backlogs", "work/boards", "work/boards/*", "work/teamsettings"),
    *("work/teamsettings/iterations", "work/teamsettings/iterations/*"),
    *("work/teamsettings/iterations/*/capacities",),
    *("work/teamsettings/iterations/*/workitems", "work/teamsettings/teamfieldvalues"),
    *("build/builds", "build/builds/*", "build/builds/*/changes"),
    *("build/builds/*/logs", "build/builds/*/logs/*", "build/builds/*/tags"),
    *("build/builds/*/timeline", "build/builds/*/timeline/*"),
    *("build/builds/*/workitems", "build/definitions", "build/definitions/*"),
    *("build/definitions/*/revisions", "build/folders"),
    *("pipelines", "pipelines/*", "pipelines/*/runs", "pipelines/*/runs/*"),
    *("pipelines/*/runs/*/logs", "pipelines/*/runs/*/logs/*"),
    *("test/runs", "test/runs/*", "test/runs/*/results", "test/runs/*/results/*"),
    *("wiki/wikis", "wiki/wikis/*", "wiki/wikis/*/pages", "wiki/wikis/*/pages/*"),
}

# The parameters an address may have, in small letters. The ones of VALUES take only the
# values that are there, since others add a credential, or bring many files at once.
PARAMETERS = {
    *("api-version", "$compareto", "$depth", "$skip", "$timeframe", "$top"),
    *("builddefids", "continuationtoken", "isautomated", "maxlastupdateddate"),
    *("minlastupdateddate", "planids", "publishcontext", "runtitle", "state"),
    *("artifactid", "asof", "baseversion", "baseversionoptions", "baseversiontype"),
    *("branchname", "buildids", "buildnumber", "builduri", "comparisonversion"),
    *("definitionids", "definitions", "deletedfilter", "detailstoinclude"),
    *("diffcommoncommit", "endline", "errorpolicy", "fields", "filter"),
    *("filtercontains", "ids", "includeallproperties", "includecontent"),
    *("includecontentmetadata", "includelatestbuilds", "includelinks"),
    *("includenotapplicable", "includerundetails", "includestatuses"),
    *("includeworkitemrefs", "latestprocessedchange", "lateststatusesonly"),
    *("maxbuildsperdefinition", "maxtime", "mintime", "name", "order", "outcomes"),
    *("path", "peeltags", "policytype", "queryorder", "queues", "reasonfilter"),
    *("recursionlevel", "repositoryid", "repositorytype", "requestedfor"),
    *("resultfilter", "revision", "scope", "scopepath", "skip", "startline"),
    *("statefilter", "statusfilter", "tagfilters", "targetversion"),
    *("targetversionoptions", "targetversiontype", "top"),
    *(
        f"searchcriteria.{one}"
        for one in (
            *("$skip", "$top", "author", "creatorid", "fromcommitid", "fromdate"),
            *("historymode", "ids", "includelinks", "includeworkitems"),
            *("itempath", "itemversion.version", "itemversion.versionoptions"),
            *("itemversion.versiontype", "compareversion.version"),
            *("compareversion.versiontype", "maxtime", "mintime", "refname"),
            *("querytimerangetype", "repositoryid", "reviewerid", "sourcerefname"),
            *("sourcerepositoryid", "status", "targetrefname", "title", "tocommitid"),
            *("todate", "user"),
        )
    ),
    *(
        f"versiondescriptor.{one}"
        for one in ("version", "versionoptions", "versiontype")
    ),
}
VALUES = {
    # signedContent adds a link that opens with no login.
    "$expand": {"all", "clauses", "fields", "links", "minimal", "none", "relations"}
    | {"wiql"},
    # zip brings every file of a folder, whatever its name.
    "$format": {"json", "text"},
}
# The ones that name a file, or a folder.
PATHS = {"path", "scopepath"}
