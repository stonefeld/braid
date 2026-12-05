from typing import Optional, Protocol

from braid.commands import config, plan, plugin, upgrade, version
from braid.commands import help as help_


class Command(Protocol):
    summary: str

    def run(self, args: list[str]) -> Optional[int]: ...


# One line per command; a test fails when a module in this folder is missing here.
COMMANDS: dict[str, Command] = {"config": config, "help": help_, "plan": plan, "plugin": plugin, "upgrade": upgrade, "version": version}
