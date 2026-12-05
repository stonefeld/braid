from pathlib import Path

from braid.errors import BraidError


def version() -> str:
    path = Path(__file__).resolve().parents[1] / "VERSION"
    try:
        return path.read_text().strip()
    except FileNotFoundError:
        raise BraidError(f"no VERSION at {path} — reinstall braid") from None
