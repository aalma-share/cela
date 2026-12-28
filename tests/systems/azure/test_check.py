"""Azure runs only the reads on its list, and in the connection's subscription."""

import json
import re
import shlex
import unittest
from pathlib import Path

from base.errors import RefusedError
from base.systems import systems
from systems.azure import check, commands

OWN = "11111111-1111-1111-1111-111111111111"
OTHER = "22222222-2222-2222-2222-222222222222"
SETTINGS = {"subscription": OWN, "signs_in_as": "reader@example.com", "tenant": None}
CASES = json.loads(Path(__file__).with_name("cases.json").read_text(encoding="utf-8"))
ARM = f"https://management.azure.com/subscriptions/{OWN}"
REST = "rest --method GET --url"


def asked(line: str) -> dict:
    return {"args": shlex.split(line), "file": None}


def command(line: str) -> check.Command:
    return check.command(asked(line), SETTINGS)


class WithCases(unittest.TestCase):
    def refused(self, line: str, said: str) -> None:
        with self.subTest(line), self.assertRaises(RefusedError) as caught:
            command(line)
        if said not in str(caught.exception):
            self.fail(f"{line}: {caught.exception}")


class EachCase(WithCases):
    """Every one is a label and a command, with {own} for the subscription's id."""

    def test_the_reads_are_let_through(self) -> None:
        for label, line in CASES["let_through"]:
            with self.subTest(label):
                request = asked(line.replace("{own}", OWN))
                self.assertEqual(check.check(request, SETTINGS), "read")

    def test_the_rest_is_refused(self) -> None:
        for kind in ("refused", "of_another_type", "refused_now"):
            for label, line in CASES[kind]:
                with self.subTest(label), self.assertRaises(RefusedError):
                    command(line.replace("{own}", OWN))

    def test_every_command_on_the_list_is_let_through_with_each_option(self) -> None:
        # These take some of their options only together.
        together = {"rest", "resource show", commands.WHY}
        for name, known in commands.COMMANDS.items():
            given = {option: "one" for option in known.values()}
            whole = commands.IDS - commands.IDS_OR_NAMES
            given |= {x: f"/subscriptions/{OWN}/x" for x in whole & set(given)}
            given |= {
                "--query": commands.LISTS.only_with.get(name, "{a:continuationToken}")
            }
            given |= {"--subscription": OWN} if "--subscription" in given else {}
            for option, one in known.items():
                args = [*name.split(), option, given[one]]
                if name in commands.LISTS.only_with and one != "--query":
                    args += ["--query", given["--query"]]
                if name not in together:
                    request = {"args": args, "file": None}
                    with self.subTest(name, option=option):
                        self.assertEqual(check.check(request, SETTINGS), "read")


class TheSubscription(WithCases):
    def test_it_is_added_to_what_takes_one(self) -> None:
        added = ["--subscription", OWN]
        self.assertEqual(command("group list").args, ["group", "list", *added])
        given = f"group list --subscription {OWN.upper()}"
        self.assertEqual(command(given).args, shlex.split(given))
        for line in ("ad signed-in-user show", f"{REST} {ARM}"):
            self.assertEqual(command(line).args, shlex.split(line))

    def test_no_other_is_read(self) -> None:
        for line in (
            f"group list --subscription {OTHER}",
            "group list --subscription sub-data-prod",
            "group list --subscription",
            f"group list --subscription {OWN} {OTHER}",
        ):
            self.refused(line, "its own subscription and no other")
        for line in (
            f"resource show --ids /subscriptions/{OTHER}/resourceGroups/g",
            f"resource show --ids /subscriptions/{OWN}/x /subscriptions/{OTHER}/x",
            f"resource show --ids /SUBSCRIPTIONS//{OTHER}/x",
            f"{REST} https://management.azure.com/%73ubscriptions/{OTHER}/x",
            f"resource show --ids %2Fsubscriptions%2F{OTHER}%2Fx",
            f"resource show --ids %252Fsubscriptions%252F{OTHER}",
            f"resource show --ids /subscriptions/{OWN}0/x",
            f"role assignment list --scope /subscriptions/{OTHER}",
            f"{REST} https://management.azure.com/subscriptions/{OTHER}/x",
            f"{REST} {ARM}/../{OTHER}/subscriptions/{OTHER}",
            f"monitor log-analytics query -w W --analytics-query"
            f" \"T | where id has '/subscriptions/{OTHER}/'\"",
        ):
            self.refused(line, "is not this connection's subscription")

    def test_nothing_above_it_nor_beside_it_is_read(self) -> None:
        for scope in (
            "/",
            "/providers/Microsoft.Management/managementGroups/m",
            "providers/Microsoft.Management/managementGroups/m",
            "/subscriptions",
            "/subscriptions/",
            "//subscriptions/" + OWN,
        ):
            self.refused(f"role assignment list --scope '{scope}'", "--scope is of")
            self.refused(f"monitor metrics list --resource '{scope}'", "--resource is")
        # Where only a whole id does, one of these would go out as the whole tenant's.
        for nothing in ("", " ", "x"):
            for line in (
                "policy assignment show -n a --scope",
                "policy exemption show -n a --scope",
                "role definition list --scope",
                "tag list --resource-id",
                "eventgrid event-subscription show -n a --source-resource-id",
                "monitor metrics list-namespaces --resource-uri",
                "security assessment show -n a --assessed-resource-id",
                "resource show --ids",
            ):
                self.refused(f"{line} '{nothing}'", "is of this connection's")
        command("monitor app-insights query --app A --analytics-query traces")
        for path in (
            "",
            "/",
            "/subscriptions",
            "/subscriptions?api-version=2022-12-01",
            "/subscriptions/?x=1",
            "/providers/Microsoft.Management/managementGroups",
            "/tenants",
            f"//subscriptions/{OWN}/x",
            # The CLI would not find in it which subscription it is of.
            f"/%73ubscriptions/{OWN}/resourceGroups",
            f"/subscriptions%2F{OWN}/resourceGroups",
        ):
            self.refused(f"{REST} 'https://management.azure.com{path}'", "path begins")

    def test_a_region_is_not_looked_up_in_the_subscription_of_the_terminal(
        self,
    ) -> None:
        for line in (
            "resource list --location 'West Europe'",
            "vm list-usage -l 'west europe'",
            "network watcher connection-monitor list -l='West Europe'",
        ):
            self.refused(line, "written as westeurope")
        command("vm list-usage -l westeurope")
        # What these do needs one that the CLI looks for there.
        for line in (
            "functionapp list-flexconsumption-locations",
            "vm extension image list",
            "vm image show --urn a:b:c:d",
        ):
            self.refused(line, "chosen in the terminal")
        self.refused("containerapp hostname list -g G -n C -l x", "does not take '-l'")

    def test_what_goes_by_the_terminals_tenant_says_so(self) -> None:
        for line, by_the_terminal in (
            ("group list", False),
            ("ad sp show --id A", True),
            ("role assignment list --all", True),
            (f"{REST} {ARM}/resourceGroups", False),
            (f"{REST} https://api.loganalytics.io/v1/workspaces/w/query", True),
            (f"{REST} https://f.services.ai.azure.com/api/projects/p/agents", True),
        ):
            with self.subTest(line):
                self.assertEqual(command(line).by_the_terminal, by_the_terminal)


class TheOptions(WithCases):
    def test_each_command_has_its_own(self) -> None:
        for line in (
            # What these do, and why they are not there, is in reads.toml.
            f"account show -n {OTHER}",
            f"account show -s {OTHER}",
            "keyvault secret list --id https://example.invalid",
            "acr repository list -n R --suffix example.invalid",
            "acr repository list -n R -u someone -p NOTASECRET",
            "containerapp logs show -n C -g G --follow true",
            "policy assignment list --management-group M",
            # Of another command, and of every one but these.
            "group list --ids x",
            "group list --debug",
            "group list --verbose",
            "group list --help",
            "group list -h",
            f"ad sp show --id A --subscription {OWN}",
            # Not written as it is listed.
            "group list --out json",
            "group list -ojson",
            "group list --QUERY x",
            "group list -- x",
            "group list -",
        ):
            self.refused(line, "does not take")

    def test_one_given_twice_is_refused_by_any_of_its_names(self) -> None:
        for line in (
            "group list -o json -o table",
            "group list -o json --output table",
            "acr show --name A -n B",
            f"{REST} {ARM} -u https://example.invalid",
            f"{REST} {ARM} --uri https://example.invalid",
            "monitor metrics list --metrics A --metric B",
        ):
            self.refused(line, "given twice")


class TheValues(WithCases):
    def test_a_name_goes_into_an_address_and_cannot_change_it(self) -> None:
        for line in (
            "keyvault secret list --vault-name example.invalid/",
            "keyvault secret list --vault-name 'example.invalid#'",
            "keyvault secret list --vault-name 'example.invalid?'",
            "keyvault secret list --vault-name 'example.invalid\\'",
            "keyvault secret list --vault-name example.invalid%2F",
            "acr repository list -n example.invalid/",
            "webapp show -g G -n W/config/appsettings",
            "apim api show -g G --service-name A --api-id 'I?x=1'",
            "datafactory pipeline-run show -g G --factory-name F --run-id X/y",
            "network vnet show -g G -n \"'..'\"",
            "network vnet show -g G -n '\"V\"'",
        ):
            self.refused(line, "a name has no quotes")

    def test_a_path_is_only_names(self) -> None:
        for line in (
            "resource show -g G --resource-type 'Microsoft.Web/sites?x=1' -n F",
            "resource show -g G --resource-type /Microsoft.Web/sites -n F",
            "resource show -g G --parent 'servers/s#' --resource-type d -n F",
            "acr repository show-tags -n R --repository 'app?x'",
            "resource show -g G --parent servers//s --resource-type d -n F",
        ):
            self.refused(line, "which is not a name")

    def test_none_goes_up(self) -> None:
        for line in (
            "resource show -g G --parent servers/../x --resource-type d -n F",
            "resource show -g G --parent .. --resource-type d -n F",
            "resource show -g G --parent servers/%2e%2E --resource-type d -n F",
            f"resource show --ids /subscriptions/{OWN}/../x",
            f"resource show --ids /subscriptions/{OWN}/..",
            f"resource show --ids '/subscriptions/{OWN}/..?x'",
            f"{REST} {ARM}/%2e%2e/x",
            f"{REST} {ARM}/./x",
            "webapp show -g G -n=..",
            "webapp show -g .. -n W",
        ):
            self.refused(line, "no path may go up")

    def test_a_resource_is_read_whole_only_if_its_type_is_on_the_list(self) -> None:
        web = f"/subscriptions/{OWN}/resourceGroups/g/providers/Microsoft.Web"
        show = "resource show -g G -n N"
        for line in (
            f"{show} --namespace Microsoft.Web --parent sites/w --resource-type config",
            f"{show} --namespace Microsoft.Web --parent sites --resource-type w",
            f"{show} --namespace Microsoft.X --resource-type sites",
            f"resource show --ids {web}/sites/w/config/appsettings",
            f"resource show --ids {web}/sites/w {web}/certificates/c",
            f"resource show --ids {web}/sites/w/listKeys",
            f"resource show --ids {web}/connections/providers",
            f"resource show --ids {web}/sites/w/providers/Microsoft.Web/certificates/c",
            f"{REST} https://management.azure.com{web}/sites/w/%63onfig/web",
            f"{REST} {ARM}/providers",
            f"{REST} {ARM}/providers/Microsoft.Web",
        ):
            self.refused(line, "is not one of the types of resource")
        for line in (
            show,
            f"{show} --namespace Microsoft.Web",
            f"{show} --resource-type sites",
            # The CLI would drop what comes after the second.
            f"{show} --resource-type Microsoft.Web/sites/slots",
            f"{show} --parent sites/w --resource-type Microsoft.Web/slots",
        ):
            self.refused(line, "az resource show runs with --ids, or with")
        self.refused(f"resource show --ids '{web}/sites/w?x=1'", "has no ? # %")

    def test_its_type_is_the_same_in_any_case_and_wherever_it_is(self) -> None:
        for path in (
            "",
            "/resourceGroups",
            "/RESOURCEGROUPS/g/PROVIDERS/MICROSOFT.WEB/SITES/w",
            "/resourceGroups/g/providers/Microsoft.Web/sites/w/",
            "/providers/Microsoft.Web/sites",
            "/resourceGroups/secrets/providers/Microsoft.Sql/servers/key/databases/token",
        ):
            for start in (
                REST + " " + ARM,
                f"resource show --ids /subscriptions/{OWN}",
            ):
                with self.subTest(path):
                    command(start + path)

    def test_what_is_for_cmd_exe_is_a_text_like_any_other(self) -> None:
        line = "group list --query 'a & b | c > d < e ^ f % g !'"
        self.assertEqual(command(line).args[3], "a & b | c > d < e ^ f % g !")


class ARequest(WithCases):
    def test_one_with_nothing_is_refused(self) -> None:
        self.refused("", "no command was given")
        self.refused("az group list", "leave az out")

    def test_why_a_run_failed_takes_which_run_and_nothing_else(self) -> None:
        line = f"{commands.WHY} -g G --factory-name F --run-id X"
        asked_for = command(line)
        self.assertEqual(asked_for.failed_run["--run-id"], ["X"])
        self.assertEqual(asked_for.failed_run["--subscription"], [OWN])
        command(f"{line} --subscription {OWN}")
        command(f"{line} -o json")
        for odd in (
            f"{commands.WHY} -g G --run-id X",
            f"{commands.WHY} -g G --factory-name F --run-id",
            f"{line} Y",
            f"{line} --query status",
            f"{line} -o table",
        ):
            self.refused(odd, "and nothing else")
        self.refused(f"{line} --subscription {OTHER}", "no other")
        self.refused(f"{commands.WHY} -g G --factory-name F --run-id X/y", "no quotes")

    def test_a_page_of_data_factory_says_whether_there_is_another(self) -> None:
        line = "datafactory pipeline-run query-by-factory -g G --factory-name F"
        command(f"{line} --query '{{more: continuationToken, n: length(value)}}'")
        self.refused(f"{line} --query 'length(value)'", "may come empty")
        command("datafactory pipeline list -g G --factory-name F --query '[].name'")
        filters = "--filters operand=Status operator=Equals values=Failed"
        more = "--filters operand=PipelineName operator=Equals 'values=My pipe'"
        order = "--order-by order-by=RunStart order=DESC"
        token = "--continuation-token=+RID:~a/b==#RT:1"
        command(f"{line} {filters} {more} {order} '{token}'")
        for together in (
            f"{filters} operand=PipelineName operator=Equals values=P",
            f"{filters} Operand=PipelineName Operator=Equals Values=P",
        ):
            self.refused(f"{line} {together}", "a --filters of its own")
        self.refused(f"{line} {order} order-by=Status", "a --order-by of its own")

    def test_a_secret_that_the_cli_prints_needs_its_own_query(self) -> None:
        for name, only in commands.LISTS.only_with.items():
            with self.subTest(name):
                command(f"{name} --query '{only}'")
            self.refused(name, f'runs only with --query "{only}"')
            self.refused(f"{name} --query '{only} | @'", "runs only with")
            self.refused(f"{name} --query", "runs only with")

    def test_a_parameter_is_one_on_the_list(self) -> None:
        vm = f"{ARM}/resourceGroups/g/providers/Microsoft.Compute/virtualMachines/v"
        not_one = "is not one of the parameters"
        # The CLI would read two parameters in each of these, and one is $expand.
        for pair in (
            'u"x=",("$expand","userData")',
            "b'x=',('$expand','userData')",
            "r'x=',('$expand','userData')",
            "U'x=',['$expand','userData']",
            "('x=',('$expand','userData'))",
            "{'$expand':'userData','x':'='}",
        ):
            args = ["rest", "--method", "GET", "--url", vm, "--uri-parameters", pair]
            with self.subTest(pair), self.assertRaisesRegex(RefusedError, not_one):
                check.check({"args": args, "file": None}, SETTINGS)
        for query in (
            "%09$expand=userData",
            "%24EXPAND=userData",
            "x%20=1",
            "%2524top=1",
            "api-version=2024-07-01&$select=name",
        ):
            self.refused(f"{REST} '{vm}?{query}'", not_one)
        command(f"{REST} {vm} --uri-parameters '$filter=x eq 1' api-version=2024-07-01")
        command(f"{REST} '{vm}?api-version=2024-07-01&%24skipToken=x'")

    def test_rest_goes_only_where_the_token_is_microsofts(self) -> None:
        for host in (
            "graph.microsoft.com",
            "example.vault.azure.net",
            "example.blob.core.windows.net",
            "example.azurewebsites.net",
            "example.azure-api.net",
            "example.scm.azurewebsites.net",
            "dev.azure.com",
            "services.ai.azure.com",
            "x.y.openai.azure.com",
            "management.azure.com.example.invalid",
        ):
            self.refused(f"{REST} https://{host}/x", "would send the owner's token")
        self.refused(f"{REST} https://ｍanagement.azure.com/x", "not ASCII")
        self.refused(f"{REST} '{ARM}/x y'", "has a space")
        self.refused(f"{REST} {ARM}//x", "two / together")


class TheList(WithCases):
    def test_only_what_prints_no_value_may_name_a_secret(self) -> None:
        named = {x for x in commands.COMMANDS if check.names_a_secret(x)}
        no_value = (
            # Names, dates and the public half of a key: the rest stays in there.
            r"keyvault secret list(-deleted|-versions)?",
            r"keyvault (key|certificate) (list(-deleted|-versions)?|show)",
            r"keyvault (list|list-deleted|show|network-rule list|private-.*)",
            r"sshkey (list|show)",
            # Whether it may send or listen. Its keys are another command's.
            r"(eventhubs|relay|servicebus) .*authorization-rule (list|show)",
            # The names of secrets, and how people sign in, with no --show-values.
            r"containerapp (auth show|(job )?secret list)",
            r"ad app federated-credential list",
            r"acr config authentication-as-arm show",
            # A word with another inside.
            r"cosmosdb cassandra keyspace .*",
        )
        for name in named - set(commands.LISTS.only_with):
            with self.subTest(name):
                self.assertTrue(any(re.fullmatch(one, name) for one in no_value))

    def test_no_option_goes_elsewhere_nor_adds_to_an_answer(self) -> None:
        never = re.compile(
            "--(next-token|marker|skip-?token|expand.*|password|username|suffix|refresh"
            "|management-group|hsm-name|include-(?!default|deleted|managed|pending).*"
            "|show-(?!cluster|details|mine).*|full-ed-url|file|template.*|endpoint|auth-mode"
            "|debug|verbose|help|output-file|body|follow|defaults)"
        )
        whole = {"--id": r"ad .*|cosmosdb mongodb role definition .*"}
        whole |= {"--ids": "resource show", "--url": "rest", "--headers": "rest"}
        reviewed_before = {"role assignment list": {"--include-groups"}}
        reviewed_before["role assignment list"] |= {"--include-inherited"}
        for name, known in commands.COMMANDS.items():
            for option in set(known) - reviewed_before.get(name, set()):
                with self.subTest(name, option=option):
                    self.assertIsNone(never.fullmatch(option))
                    self.assertRegex(name, f"^({whole.get(option, '.*')})$")

    def test_what_was_left_out_is_refused_and_says_why(self) -> None:
        self.assertEqual(set(commands.LISTS.left_out) & set(commands.COMMANDS), set())
        for name, why in commands.LISTS.left_out.items():
            self.refused(name, why)
        self.refused("acr credential show -n r", "may have one")
        self.refused("storage account create -n s", "not one of the reads")

    def test_the_page_shows_every_command(self) -> None:
        azure = systems()["azure"]
        self.assertEqual(azure.commands, commands.LISTS.reads)
        self.assertEqual(azure.reads, tuple(commands.LISTS.reads))
        listed = [name for line in commands.LISTS.reads.values() for name in line]
        self.assertEqual(len(listed), len(commands.COMMANDS))
        self.assertEqual(azure.exceptions, {})
        self.assertTrue(azure.environment)

    def test_the_types_are_written_as_they_are_looked_for(self) -> None:
        for each in commands.TYPES:
            self.assertEqual(each, each.lower().strip("/"))

    def test_each_kind_of_value_is_of_an_option_there_is(self) -> None:
        options = {x for known in commands.COMMANDS.values() for x in known.values()}
        kinds = (commands.IDS, commands.PATHS, commands.WORDS)
        self.assertLessEqual(set().union(*kinds), options)
        self.assertEqual(len(set().union(*kinds)), sum(map(len, kinds)))


class TheSettings(unittest.TestCase):
    def test_those_of_a_connection_pass(self) -> None:
        check.check_settings(SETTINGS)
        check.check_settings({**SETTINGS, "subscription": OWN.upper(), "tenant": OTHER})

    def test_one_with_a_mistake_says_which(self) -> None:
        for key, given in (
            ("subscription", "sub-data-prod"),
            ("subscription", f"{OWN} "),
            ("subscription", f"/subscriptions/{OWN}"),
            ("tenant", "example.com"),
            ("signs_in_as", "reader"),
            ("signs_in_as", "a reader@example.com"),
        ):
            with self.subTest(given), self.assertRaisesRegex(ValueError, key):
                check.check_settings({**SETTINGS, key: given})


if __name__ == "__main__":
    unittest.main()
