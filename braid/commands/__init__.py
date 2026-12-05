from typing import Optional, Protocol

from braid.commands import audit, config, design, doctor, init, learn, orchestrate, plan, plugin, review, spawn, upgrade, version
from braid.commands import help as help_


class Command(Protocol):
    summary: str

    def run(self, args: list[str]) -> Optional[int]: ...


# One line per command; a test fails when a module in this folder is missing here.
COMMANDS: dict[str, Command] = {
    "audit": audit,
    "config": config,
    "design": design,
    "doctor": doctor,
    "help": help_,
    "init": init,
    "learn": learn,
    "orchestrate": orchestrate,
    "plan": plan,
    "plugin": plugin,
    "review": review,
    "spawn": spawn,
    "upgrade": upgrade,
    "version": version,
}
