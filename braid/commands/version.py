from braid import BraidError, ui, version

summary = "print the engine version"


def run(args: list[str]) -> None:
    if args:
        raise BraidError("braid version takes no arguments")
    ui.result(version())
