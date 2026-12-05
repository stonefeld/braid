from pathlib import Path

from braid import ui
from braid.domain import config, seat
from braid.errors import BraidError
from braid.run import git

summary = "run the review seat in a worker's worktree, and print its verdict"


def run(args: list[str]) -> None:
    if len(args) != 1 or args[0].startswith("-"):
        raise BraidError("usage: braid review <worktree>")
    worktree = Path(git("rev-parse", "--show-toplevel", cwd=args[0]))
    review = seat.resolve(config.load(worktree), "review")
    ui.result(seat.line(review))

    if seat.launch(review, worktree, "", headless=True) != 0:
        raise BraidError(f"the review seat's {review.agent_name} failed in {worktree}")
    ui.result(f"verdict: {seat.verdict(worktree / '.braid' / 'run' / 'review.md')}")
