from pathlib import Path

from braid import ui
from braid.domain import config, seat
from braid.errors import BraidError
from braid.run import git

summary = "open the design seat on a feature, here"


def run(args: list[str]) -> int:
    if len(args) != 1 or args[0].startswith("-"):
        raise BraidError("usage: braid design <feature>")
    design = seat.resolve(config.load(Path.cwd()), "design")
    ui.result(seat.line(design))
    return seat.launch(design, Path(git("rev-parse", "--show-toplevel")), args[0])
