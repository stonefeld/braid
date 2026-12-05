from pathlib import Path

from braid import ui
from braid.domain import config, seat
from braid.errors import BraidError
from braid.run import git

summary = "run the audit seat on the feature branch, and print its verdict"


def run(args: list[str]) -> None:
    if len(args) != 1 or args[0].startswith("-"):
        raise BraidError("usage: braid audit <feature>")
    checkout = Path(git("rev-parse", "--show-toplevel"))
    audit = seat.resolve(config.load(checkout), "audit")
    ui.result(seat.line(audit))

    if seat.launch(audit, checkout, args[0], headless=True) != 0:
        raise BraidError(f"the audit seat's {audit.agent_name} failed in {checkout}")
    ui.result(f"verdict: {seat.verdict(checkout / '.braid' / 'run' / 'audit.md')}")
