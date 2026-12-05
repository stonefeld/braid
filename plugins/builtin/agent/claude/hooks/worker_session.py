# SessionStart, as `worker_session.py <worktree>`: the contract and the slice, so they survive a compaction and a --continue.
# Registered only in a worktree braid prepared, so every session here is a worker's.

import json
import sys
from pathlib import Path

from braid import ui

RUN = ".braid/run"
# Claude Code inlines a hook's context only up to about ten thousand characters, and shows the first two thousand of
# anything longer. What does not fit is replaced by a pointer to its file, largest and most repeated first.
BUDGET = 9000
SEPARATOR = "\n\n---\n\n"
SLICE_POINTER = f"# Your assigned slice\n\nIt is in {RUN}/slice.md, and in the prompt that started this session. Read it before changing anything."
CONTRACT_POINTER = (
    f"# Worker contract\n\nYour operating contract is in {RUN}/contract.md and did not fit here. Read all of it now, "
    f"before changing anything, and follow it exactly. You never touch the remote, and you commit everything and write {RUN}/report.md before you finish."
)
NO_SLICE = f"# No assigned slice\n\nThis worktree has no {RUN}/slice.md. Ask what you are meant to implement before changing anything."


def main(worktree: Path) -> None:
    assigned = worktree / RUN / "slice.md"
    if assigned.is_file():
        slice_text, pointer = "# Your assigned slice\n\n" + assigned.read_text(encoding="utf-8"), SLICE_POINTER
    else:
        slice_text = pointer = NO_SLICE

    contract = worktree / RUN / "contract.md"
    context = fitted(contract.read_text(encoding="utf-8") if contract.is_file() else "", slice_text, pointer)
    ui.result(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": context}}))


def fitted(contract: str, assigned: str, pointer: str) -> str:
    """Everything, or as much as fits with pointers for the rest."""
    for parts in ([contract, assigned], [contract, pointer]):
        context = SEPARATOR.join(part for part in parts if part)
        if len(context) <= BUDGET:
            return context
    return SEPARATOR.join([CONTRACT_POINTER, pointer])


if __name__ == "__main__":
    main(Path(sys.argv[1]))
