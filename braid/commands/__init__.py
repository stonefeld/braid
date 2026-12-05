from typing import Optional, Protocol

from braid.commands import audit, config, design, orchestrate, plan, plugin, review, upgrade, version
from braid.commands import help as help_


class Command(Protocol):
    summary: str

    def run(self, args: list[str]) -> Optional[int]: ...


# One line per command; a test fails when a module in this folder is missing here.
COMMANDS: dict[str, Command] = {
    "audit": audit,
    "config": config,
    "design": design,
    "help": help_,
    "orchestrate": orchestrate,
    "plan": plan,
    "plugin": plugin,
    "review": review,
    "upgrade": upgrade,
    "version": version,
}
