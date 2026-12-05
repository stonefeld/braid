from pathlib import Path

from braid import BraidError, ui

summary = "print the engine version"


def run(args: list[str]) -> None:
    if args:
        raise BraidError("braid version takes no arguments")
    ui.result(number())


def number() -> str:
    path = Path(__file__).resolve().parents[2] / "VERSION"
    try:
        return path.read_text().strip()
    except FileNotFoundError:
        raise BraidError(f"no VERSION at {path} — reinstall braid") from None
