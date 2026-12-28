"""What may be asked of the Azure CLI: each command, with the options it may have.

Everything here is a list of what is allowed, and what is missing is refused. A list of
bad verbs is never as long as Microsoft's, and a verb that reads is not enough either:
`acr credential show` and `containerapp secret show` read, and print a secret.

The commands are in reads.toml, which says how each one came to be there, and those that
were looked at and left out in left-out.toml. Both were made from the code of the Azure
CLI 2.88.0 and 2.92.0. The few that are of an extension have versions of their own.
"""

from pathlib import Path

from systems.azure.arguments import read_lists


def _takes_it(command: str) -> bool:
    """Whether a command takes --subscription, which Cela then adds.

    Those of the directory do not, and to `az rest` it would change nothing.
    """
    return command != "rest" and not command.startswith("ad ")


LISTS = read_lists(
    Path(__file__).parent, lambda name: "--subscription" if _takes_it(name) else ""
)
COMMANDS = LISTS.commands

# What a value may be, by its option. Any other is a plain name, or a number or a date.
# The whole id of a resource, or of what contains it.
IDS = {
    *("--app", "--assessed-resource-id", "--ids", "--resource", "--resource-id"),
    *("--resource-uri", "--scope", "--source-resource-id"),
}
# The ones where a name does as well, which the CLI then looks for in the subscription.
# In the others what is given goes first in the address, where an empty one is the
# whole tenant.
IDS_OR_NAMES = {"--app", "--resource"}
# Names with a slash between them, such as Microsoft.Web/sites or team/image.
PATHS = {
    *("--namespace", "--parent", "--repository", "--resource-namespace"),
    *("--resource-parent", "--resource-type", "--type"),
}
# The asker's own words: a query, a filter, what a thing is called on the screen.
WORDS = {
    *("--aggregation", "--analytics-query", "--continuation-token", "--dimension"),
    "--display-name",
    *("--filter", "--filter-display-name", "--headers", "--metrics", "--orderby"),
    *("--query", "--tag", "--timespan", "--uri-parameters", "--url"),
}

# The directory is the tenant's and not a subscription's: these, and `az rest` out of
# management, go by the tenant that the owner's terminal has chosen.
BY_THE_TERMINAL = {
    *(command for command in COMMANDS if command.startswith("ad ")),
    # It takes from the directory the name of whoever has each role.
    "role assignment list",
}

# Cela's own, in factory.py: the CLI has none that follows a run into those it called.
WHY = "datafactory pipeline-run why"

# Where `az rest` may go with the session's token. Microsoft runs all of them: where a
# customer runs their own code, the token would be theirs.
MANAGEMENT = "management.azure.com"
HOSTS = {MANAGEMENT, "api.loganalytics.io", "api.applicationinsights.io"}
HOSTS_UNDER = {
    *("services.ai.azure.com", "cognitiveservices.azure.com", "openai.azure.com"),
}
# What a resource read whole may be, in `resource show` and in an address of management,
# by its type. Some answer with a credential even to a GET, such as an ExpressRoute
# circuit or an API Management backend, so each was looked at for what its answer has.
# The ones with no service before them are the subscription itself and its groups.
TYPES = {
    *("", "resourcegroups", "resourcegroups/resources", "resources"),
    *(
        f"microsoft.apimanagement/service{under}"
        for under in (
            *("", "/apis", "/apis/operations", "/apis/operations/policies"),
            *("/apis/policies", "/policies", "/products", "/products/policies"),
            *("/workspaces", "/workspaces/apis"),
        )
    ),
    *("microsoft.app/containerapps", "microsoft.app/containerapps/revisions"),
    *(
        f"microsoft.authorization/{what}"
        for what in (
            *("policyassignments", "roleassignments", "roledefinitions"),
            *("roleassignmentscheduleinstances", "roleeligibilityscheduleinstances"),
        )
    ),
    *(
        f"microsoft.cognitiveservices/accounts{under}"
        for under in (
            *("", "/capabilityhosts", "/connections", "/deployments", "/projects"),
            *("/projects/capabilityhosts", "/projects/connections"),
        )
    ),
    "microsoft.compute/virtualmachines",
    "microsoft.containerregistry/registries",
    *(
        f"microsoft.datafactory/factories{under}"
        for under in (
            *("", "/adfcdcs", "/credentials", "/dataflows", "/datasets"),
            *("/globalparameters", "/integrationruntimes", "/linkedservices"),
            *("/managedvirtualnetworks", "/pipelineruns", "/pipelines", "/triggers"),
            "/managedvirtualnetworks/managedprivateendpoints",
        )
    ),
    "microsoft.keyvault/vaults",
    "microsoft.managedidentity/identities",
    "microsoft.managedidentity/userassignedidentities",
    *(
        f"microsoft.network/{what}"
        for what in (
            *("networkinterfaces", "networksecuritygroups", "privatednszones"),
            *("privatednszones/virtualnetworklinks", "privateendpoints"),
            *("privateendpoints/privatednszonegroups", "routetables"),
            *("virtualnetworks", "virtualnetworks/subnets"),
        )
    ),
    "microsoft.operationalinsights/workspaces",
    *("microsoft.sql/servers", "microsoft.sql/servers/databases"),
    *(
        "microsoft.sql/servers/firewallrules",
        "microsoft.sql/servers/virtualnetworkrules",
    ),
    "microsoft.storage/storageaccounts",
    *(
        "microsoft.web/serverfarms",
        "microsoft.web/sites",
        "microsoft.web/sites/functions",
    ),
    "microsoft.web/sites/slots",
}
# Whom the token may be asked for.
AUDIENCES = {
    *("https://management.azure.com", "https://api.loganalytics.io"),
    *("https://api.applicationinsights.io", "https://ai.azure.com"),
    "https://cognitiveservices.azure.com",
}
# Another could turn a GET into a write, as X-HTTP-Method-Override does in some places.
HEADERS = {"foundry-features"}
# These choose which of the things asked for come back, and nothing else. Others add a
# credential to an answer that has none: $expand=userData to a machine's, export=true to
# an API's, includeCredentials to a connection's.
PARAMETERS = {
    *("api-version", "$filter", "$orderby", "$skip", "$skiptoken", "$top"),
    *("after", "before", "limit", "order", "query", "scope", "timespan"),
}

# What names a credential in a path of the logs or of the AI services, also inside a
# longer word. It refuses more than it has to: a key that got through would cost more.
SECRET = (
    *("key", "secret", "credential", "password", "token", "sas", "auth", "securefile"),
    *("appsetting", "app-setting", "connectionstring", "connection-string"),
)
