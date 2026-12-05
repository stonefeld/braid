import difflib
from typing import Optional, Protocol

from braid import ui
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
from braid.errors import BraidError

HELP = ("help", "-h", "--help")


class Command(Protocol):
    summary: str

    def run(self, args: list[str]) -> Optional[int]: ...


# One line per command; a test fails when a module in braid/commands/ is missing here.
COMMANDS: dict[str, Command] = {
    "audit": audit,
    "config": config,
    "design": design,
    "doctor": doctor,
    "gate": gate,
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


def main(argv: list[str]) -> int:
    name = argv[0] if argv else "help"
    try:
        if name in HELP:
            _help(argv[1:])
            return 0
        if name not in COMMANDS:
            close = difflib.get_close_matches(name, [*COMMANDS, "help"], n=1)
            hint = f"did you mean '{close[0]}'?" if close else "see braid help"
            raise BraidError(f"unknown command '{name}' — {hint}")
        return COMMANDS[name].run(argv[1:]) or 0
    except BraidError as e:
        ui.error(str(e))
        return 1


def _help(args: list[str]) -> None:
    if args:
        raise BraidError("braid help takes no arguments")
    summaries = {name: command.summary for name, command in COMMANDS.items()}
    summaries["help"] = "print this"

    ui.result("braid — run coding agents in parallel, then weave their work into one branch")
    ui.result()
    ui.result("usage: braid <command> [options]")
    ui.result()
    for name, summary in sorted(summaries.items()):
        ui.result(f"  {name:<12} {summary}")
