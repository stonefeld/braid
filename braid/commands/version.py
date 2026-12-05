from braid import ui
from braid.errors import BraidError
from braid.version import version

summary = "print the engine version"


def run(args: list[str]) -> None:
    if args:
        raise BraidError("braid version takes no arguments")
    ui.result(version())
