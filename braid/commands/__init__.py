from typing import Optional, Protocol

from braid.commands import (
    audit,
    config,
    design,
    doctor,
    gate,
    init,
    land,
    learn,
    orchestrate,
    plan,
    plugin,
    reap,
    review,
    spawn,
    status,
    upgrade,
    version,
    wait,
    wave,
)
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
    "gate": gate,
    "help": help_,
    "init": init,
    "land": land,
    "learn": learn,
    "orchestrate": orchestrate,
    "plan": plan,
    "plugin": plugin,
    "reap": reap,
    "review": review,
    "spawn": spawn,
    "status": status,
    "upgrade": upgrade,
    "version": version,
    "wait": wait,
    "wave": wave,
}
