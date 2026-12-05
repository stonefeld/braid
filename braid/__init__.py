from pathlib import Path


class BraidError(Exception):
    def __init__(self, message: str, stderr: str = "") -> None:
        super().__init__(message)
        self.stderr = stderr


def version() -> str:
    path = Path(__file__).resolve().parents[1] / "VERSION"
    try:
        return path.read_text().strip()
    except FileNotFoundError:
        raise BraidError(f"no VERSION at {path} — reinstall braid") from None
