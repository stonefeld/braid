import re

from braid.domain.slice import Slice
from braid.errors import BraidError

FENCE = re.compile(r"^[ \t]*```[ \t]*braid[ \t]*\n.*?^[ \t]*```[ \t]*$", re.MULTILINE | re.DOTALL)
SECTIONS = """
## Contracts

<Only what spans slices: an interface two of them implement, an invariant they must
both hold, the shape of data passed between them. Anything that belongs to one slice
belongs in that slice.>

## Traps

<What will bite: coexistence with a legacy path, a chokepoint that has to keep
working, a module that looks unrelated and is not.>
"""


def waves(slices: list[Slice]) -> list[list[str]]:
    """Each slice one wave past its deepest blocker; two `setup: yes` slices never share a wave."""
    known = {s.id: s for s in slices}
    for s in slices:
        for blocker in s.blocked_by:
            if blocker not in known:
                raise BraidError(f"{s.id} is blocked by '{blocker}', which is not a slice of this feature")

    level: dict[str, int] = {}
    for s in slices:
        _depth(s.id, known, level, [])

    found: list[list[str]] = []
    for tier in sorted(set(level.values())):
        # Declaration order within a tier, so an unchanged feature plans the same.
        pending = [s for s in slices if level[s.id] == tier]
        while pending:
            wave: list[Slice] = []
            for s in pending:
                if not (s.setup and any(w.setup for w in wave)):
                    wave.append(s)
            found.append([s.id for s in wave])
            pending = [s for s in pending if s not in wave]
    return found


def lines(planned: list[list[str]]) -> list[str]:
    return [f"wave {n}: {', '.join(wave)}" for n, wave in enumerate(planned, 1)]


def document(existing: str, feature: str, planned: list[list[str]]) -> str:
    """`existing` with its braid fence rewritten, or one appended; the rest is a person's and is kept."""
    text = existing.replace("\r\n", "\n")
    fence = "```braid\n" + "\n".join(lines(planned)) + "\n```"

    updated, count = FENCE.subn(lambda _: fence, text, count=1)
    if not count:
        updated = text.rstrip() + "\n\n" + fence + "\n" if text.strip() else f"# Plan — {feature}\n\n{fence}\n"
    if not re.search(r"^##\s+Contracts", updated, re.MULTILINE):
        updated = updated.rstrip() + "\n" + SECTIONS
    return updated


def _depth(slice_id: str, known: dict[str, Slice], level: dict[str, int], path: list[str]) -> int:
    if slice_id in level:
        return level[slice_id]
    if slice_id in path:
        raise BraidError(f"a cycle in blocked-by: {' -> '.join([*path[path.index(slice_id) :], slice_id])}")
    blockers = [_depth(b, known, level, [*path, slice_id]) for b in known[slice_id].blocked_by]
    level[slice_id] = 1 + max(blockers, default=-1)
    return level[slice_id]
