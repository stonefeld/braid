from pathlib import Path

from braid import ui
from braid.domain import config, seat
from braid.domain.feature import remember
from braid.errors import BraidError
from braid.run import git

summary = "open the orchestrate seat on a feature, here"


def run(args: list[str]) -> int:
    if len(args) != 1 or args[0].startswith("-"):
        raise BraidError("usage: braid orchestrate <feature>")
    settings = config.load(Path.cwd())

    # The seats it will launch are resolved now, so a bad one fails before the session rather than an hour into it.
    later = [name for name in ("review", "audit") if settings.get(name) == "required"]
    seats = [seat.resolve(settings, name) for name in ("orchestrate", *later)]
    for each in seats:
        ui.result(seat.line(each))
    here = Path(git("rev-parse", "--show-toplevel"))
    remember(here, args[0])
    return seat.launch(seats[0], here, args[0])
