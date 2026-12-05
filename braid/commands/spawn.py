from pathlib import Path

from braid import ui
from braid.domain import seat
from braid.domain.hire import hire
from braid.errors import BraidError
from braid.run import git

summary = "start a worker on one slice: its branch and worktree off the branch you stand on, its setup hook, its agent"
USAGE = "usage: braid spawn <feature> <slice>"


def run(args: list[str]) -> None:
    if len(args) != 2 or any(arg.startswith("-") for arg in args):
        raise BraidError(USAGE)
    work, hired = hire(Path(git("rev-parse", "--show-toplevel")), *args)
    ui.result(seat.line(work))
    ui.result(f"{hired.branch} at {hired.worktree}, in {hired.launcher}")
