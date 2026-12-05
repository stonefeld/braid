import difflib
import re
from pathlib import Path
from typing import Callable

from braid.domain.config import SCHEMA, shown
from braid.errors import BraidError

# One per change of schema, keyed by the schema it reads: a file's text, rewritten at the next schema.
MIGRATIONS: dict[str, Callable[[str], str]] = {}
# A file written before it carried a schema is at the first one.
FIRST = "1"
LINE = re.compile(r"(?m)^\s*schema\s*=\s*([^\s#;]+)")


def migrate(path: Path) -> list[str]:
    """Rewrite `path` at braid's schema; the diff, empty when it already was."""
    if not path.is_file():
        return []
    before = path.read_text(encoding="utf-8")

    text = before
    for _ in range(len(MIGRATIONS)):
        step = MIGRATIONS.get(_schema(text))
        if _schema(text) == SCHEMA or step is None:
            break
        text = step(text)
    if _schema(text) != SCHEMA:
        raise BraidError(f"{shown(path)}: schema {_schema(text)} is not one braid can migrate to {SCHEMA}")

    if text == before:
        return []
    path.write_text(text, encoding="utf-8")
    return [line.rstrip("\n") for line in difflib.unified_diff(before.splitlines(True), text.splitlines(True), shown(path), shown(path))]


def _schema(text: str) -> str:
    found = LINE.search(text)
    return found[1] if found else FIRST
