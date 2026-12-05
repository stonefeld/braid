from pathlib import Path

from braid import ui
from braid.domain import config, seat
from braid.domain.repo import primary_checkout
from braid.errors import BraidError

summary = "open the braid-learn skill in the design seat to write the hooks; --machine, your seats"
SKILL = "braid-learn"


def run(args: list[str]) -> int:
    if args not in ([], ["--machine"]):
        raise BraidError("usage: braid learn [--machine]")
    checkout = primary_checkout(Path.cwd())
    if checkout is None:
        raise BraidError("not in a git repository — braid learn opens its session in one")

    learn = seat.resolve(config.load(checkout), "design")._replace(name="learn", skill=SKILL)
    ui.result(seat.line(learn))
    return seat.launch(learn, checkout, " ".join(args))
