import difflib
import re
from typing import NamedTuple, Optional

from braid.domain.config import COMPLEXITIES
from braid.errors import BraidError

KEYS = ("complexity", "setup", "blocked-by")
OPENS = re.compile(r"[ \t]*```[ \t]*braid[ \t]*")
CLOSES = re.compile(r"[ \t]*```.*")
ID = re.compile(r"[0-9A-Za-z][0-9A-Za-z._-]*")
BLOCKED_BY_HEADING = re.compile(r"#+\s*blocked\s+by\b.*", re.IGNORECASE)
TITLE = re.compile(r"#[ \t]+(.+)")


class Slice(NamedTuple):
    id: str
    complexity: str
    setup: bool
    blocked_by: tuple[str, ...]


def parse(slice_id: str, text: str) -> Slice:
    """The slice's braid block: the first ```braid fence, every key known, setup and complexity required."""
    lines = text.replace("\r\n", "\n").split("\n")
    fields = _fields(slice_id, _block(slice_id, lines))

    for key in ("complexity", "setup"):
        if key not in fields:
            raise BraidError(f"{slice_id}: {key} is required in its braid block")
    if fields["complexity"] not in COMPLEXITIES:
        raise BraidError(f"{slice_id}: complexity: {fields['complexity']} — expected low, standard or high")
    setup = fields["setup"].lower()
    if setup not in ("yes", "no"):
        raise BraidError(f"{slice_id}: setup: {fields['setup']} — expected yes or no")

    block = _ids(fields.get("blocked-by", "").replace("#", " ").split())
    prose = _ids(re.findall(r"#([0-9A-Za-z][0-9A-Za-z._-]*)", _blocked_by_section(lines)))
    if block and prose and set(block) != set(prose):
        raise BraidError(f"{slice_id}: blocked-by: {', '.join(block)} disagrees with its '## Blocked by': {', '.join(prose)} — make them match")
    return Slice(slice_id, fields["complexity"], setup == "yes", block or prose)


def heading(text: str) -> Optional[str]:
    """The slice's title, as a person reading it sees it: its first top-level heading."""
    for line in text.splitlines():
        title = TITLE.fullmatch(line.strip())
        if title:
            return title.group(1).strip()
    return None


def _block(slice_id: str, lines: list[str]) -> list[str]:
    start = next((n for n, line in enumerate(lines) if OPENS.fullmatch(line)), None)
    if start is None:
        raise BraidError(f"{slice_id}: no ```braid block — add one with complexity, setup and blocked-by")
    end = next((n for n in range(start + 1, len(lines)) if CLOSES.fullmatch(lines[n])), len(lines))
    return lines[start + 1 : end]


def _fields(slice_id: str, block: list[str]) -> dict[str, str]:
    fields: dict[str, str] = {}
    for line in block:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        key, colon, value = line.partition(":")
        if not colon:
            raise BraidError(f"{slice_id}: '{line.strip()}' is not 'key: value' in its braid block")

        key = re.sub(r"\s", "", key).lower()
        if key not in KEYS:
            close = difflib.get_close_matches(key, KEYS, n=1)
            raise BraidError(f"{slice_id}: unknown key '{key}' in its braid block" + (f" — did you mean '{close[0]}'?" if close else ""))
        if key in fields:
            raise BraidError(f"{slice_id}: '{key}' appears twice in its braid block")
        fields[key] = value.strip()
    return fields


def _blocked_by_section(lines: list[str]) -> str:
    """The `## Blocked by` section, where only a #-prefixed word is an id: it is prose, read and clicked by people."""
    section: list[str] = []
    inside = False
    for line in lines:
        if re.match(r"#+\s", line):
            inside = bool(BLOCKED_BY_HEADING.fullmatch(line))
        elif inside:
            section.append(line)
    return "\n".join(section)


def _ids(words: list[str]) -> tuple[str, ...]:
    ids: list[str] = []
    for word in words:
        word = word.strip(",")
        if ID.fullmatch(word) and word not in ids:
            ids.append(word)
    return tuple(ids)
