from pathlib import Path

from braid import ui
from braid.domain import config
from braid.errors import BraidError

summary = "every value in effect, the line it came from and the lines it overrode"


def run(args: list[str]) -> None:
    if args:
        raise BraidError("braid config takes no arguments")
    rows: list[tuple[str, str]] = []
    for label, entry in config.load(Path.cwd()).entries.items():
        rows.append((f"{label} = {entry.winner.value}", entry.winner.where()))
        rows += [(f"  overrode {line.value}", line.where()) for line in entry.overridden]
    width = max((len(text) for text, _ in rows), default=0)
    for text, where in rows:
        ui.result(f"{text:<{width}}  {where}")
