"""What starts the Azure CLI on Windows, with its own Python. Cela never imports it.

When a read finds a service that the subscription has not registered, the CLI does it
by itself, which is a change. Told that it could not, it says so instead. And a group
or a name that the owner saved as a default would narrow an answer with no sign of it.
A command is of one class or the other, and the first keeps defaults of its own too.
"""

import runpy

from azure.cli.core.commands import AzCliCommand
from azure.mgmt.core import policies
from knack.commands import CLICommand

policies.ARMAutoResourceProviderRegistrationPolicy._register_rp = lambda *_: False
for kind in (AzCliCommand, CLICommand):
    kind._resolve_default_value_from_config_file = lambda *_: None
runpy.run_module("azure.cli", run_name="__main__")
