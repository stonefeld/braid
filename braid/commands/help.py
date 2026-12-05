from braid import BraidError, commands, ui

summary = "print this"


def run(args: list[str]) -> None:
    if args:
        raise BraidError("braid help takes no arguments")
    ui.result("braid — run coding agents in parallel, then weave their work into one branch")
    ui.result()
    ui.result("usage: braid <command> [options]")
    ui.result()
    for name, module in sorted(commands.registry().items()):
        ui.result(f"  {name:<12} {module.summary}")
