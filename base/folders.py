"""Where everything of Cela's is: inside one folder, but for the images it brings."""

from dataclasses import dataclass
from pathlib import Path

# The folder this program runs from: cela/program/<version>/.
PROGRAM = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Folders:
    """The paths of one `cela` folder. Nothing here makes or reads any of them."""

    root: Path

    @property
    def program(self) -> Path:
        return self.root / "program"

    @property
    def drivers(self) -> Path:
        """The makers' libraries, one folder for each driver and version."""
        return self.root / "drivers"

    @property
    def config(self) -> Path:
        return self.root / "config"

    @property
    def app_file(self) -> Path:
        return self.config / "app.toml"

    @property
    def agents_file(self) -> Path:
        """The repositories whose agent's permissions the page shows."""
        return self.config / "agents.toml"

    @property
    def connections(self) -> Path:
        return self.config / "connections"

    @property
    def before(self) -> Path:
        """Every connection file a change replaced, by its day."""
        return self.config / "before"

    @property
    def temp(self) -> Path:
        return self.root / "temp"

    @property
    def running(self) -> Path:
        """One folder for each request that runs now."""
        return self.temp / "run"

    @property
    def images(self) -> Path:
        """The images that a request left for the agent, in a folder named by its id.

        It is out of `cela`, which the agent is told not to read, and always the same,
        so that the owner can let the agent read this one.
        """
        temp = self.root.parent / "AppData" / "Local" / "Temp"
        return temp / "cela-images"

    @property
    def looked(self) -> Path:
        """When the files of the version in use were last as they were published."""
        return self.temp / "looked"

    @property
    def alone(self) -> Path:
        """The lock of each thing that runs once at a time, such as a runbook."""
        return self.temp / "alone"

    @property
    def logs(self) -> Path:
        return self.root / "logs"

    @property
    def activity(self) -> Path:
        return self.logs / "activity"

    @property
    def activity_lock(self) -> Path:
        """Held while a line of the activity is written."""
        return self.logs / "activity.lock"

    @property
    def answers(self) -> Path:
        return self.logs / "answers"

    @property
    def history(self) -> Path:
        """What is over 30 days old: `activity` and `answers`, by the month."""
        return self.logs / "history"

    @property
    def leftovers(self) -> tuple[Path, ...]:
        """What earlier versions kept there, and nothing uses any more."""
        types = ("network.toml", "repositories.toml")
        gone = (self.connections / name for name in types)
        return self.root / "keys", self.root / "channel", *gone


def here() -> Folders:
    """Returns this machine's `cela` folder, in the home folder of the account."""
    return Folders(Path.home() / "cela")
