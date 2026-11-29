#!/usr/bin/env python3
"""SessionStart hook — loads a worker's contract and its slice.

Fires in every session, but does nothing unless the branch is <prefix>/*. That keeps
ordinary sessions — yours, the orchestrator's — free of the context tax.

The contract is injected here rather than passed in the spawn prompt so it survives a
context compaction, a `claude --continue`, and a worker the human started by hand.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

PREFIX = os.environ.get("BRAID_BRANCH_PREFIX", "agent")


def emit(context: str) -> None:
    print(
        json.dumps(
            {
                "hookSpecificOutput": {
                    "hookEventName": "SessionStart",
                    "additionalContext": context,
                }
            }
        )
    )
    sys.exit(0)


def branch_of(cwd: Path) -> str:
    try:
        result = subprocess.run(
            ["git", "-C", str(cwd), "rev-parse", "--abbrev-ref", "HEAD"],
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return result.stdout.strip() if result.returncode == 0 else ""


COMPOSE = 'cd "$1" && . "$BRAID_HOME/lib/contract.sh" && contract_compose "$(primary_checkout)"'


def contract_for(root: Path) -> str:
    """What spawn composed for this worktree.

    `.braid/contract.md` is the answer whenever braid made the worktree: the bundled
    contract, plus the repository's `docs/worker-rules.md` under `## House rules`, or
    its `docs/worker-contract.md` replacing both. Reading the file rather than
    repeating the lookup is what stops this path and the prompt path from drifting.

    The fallback is for a worktree somebody made by hand on an agent/* branch, and it
    runs the same composition through the shell rather than reimplementing it here.
    """
    composed = root / ".braid" / "contract.md"
    if composed.exists():
        return composed.read_text(encoding="utf-8")
    if not os.environ.get("BRAID_HOME"):
        return ""
    try:
        result = subprocess.run(
            ["bash", "-c", COMPOSE, "bash", str(root)],
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return result.stdout if result.returncode == 0 else ""


def toplevel(cwd: Path) -> Path:
    try:
        result = subprocess.run(
            ["git", "-C", str(cwd), "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return cwd
    return Path(result.stdout.strip()) if result.returncode == 0 and result.stdout.strip() else cwd


# Claude Code shows a hook's context inline only up to about ten thousand characters. Past
# that it saves the text to a file and shows the first two thousand, cut mid-sentence, so a
# contract over the line arrives as its opening paragraphs. What does not fit is replaced by
# a pointer to the file it came from, largest and most repeated first.
BUDGET = 9000
SEPARATOR = "\n\n---\n\n"
HOUSE_RULES = "\n## House rules\n"
SLICE_POINTER = (
    "# Your assigned slice\n\nIt is in .braid/slice.md, and in the prompt that started this "
    "session. Read it before changing anything."
)
RULES_POINTER = (
    "## House rules\n\nThis project adds its own rules to the contract above, and they carry "
    "the same weight. They did not fit here: read them now, in .braid/contract.md under "
    "'## House rules', before changing anything."
)
CONTRACT_POINTER = (
    "# Worker contract\n\nYour operating contract is in .braid/contract.md and did not fit "
    "here. Read all of it now, before changing anything, and follow it exactly. You never "
    "touch the remote, and you commit everything and write .braid/report.md before you finish."
)


def fitted(contract: str, assigned: str, pointer: str) -> str:
    """The context to inject: everything, or as much as fits with pointers for the rest."""
    bundled, marked, _ = contract.partition(HOUSE_RULES)
    candidates = [[contract, assigned], [contract, pointer]]
    if marked:
        candidates.append([bundled.rstrip(), RULES_POINTER, pointer])
    for parts in candidates:
        context = SEPARATOR.join(part for part in parts if part)
        if len(context) <= BUDGET:
            return context
    return SEPARATOR.join([CONTRACT_POINTER, pointer])


def main() -> None:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        payload = {}

    cwd = Path(payload.get("cwd") or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())
    if not branch_of(cwd).startswith(f"{PREFIX}/"):
        sys.exit(0)
    root = toplevel(cwd)

    assigned = root / ".braid" / "slice.md"
    if assigned.exists():
        slice_text = "# Your assigned slice\n\n" + assigned.read_text(encoding="utf-8")
        pointer = SLICE_POINTER
    else:
        slice_text = pointer = (
            f"# No assigned slice\n\nThis worktree is on a {PREFIX}/* branch but has no "
            ".braid/slice.md. Ask what you are meant to implement before changing anything."
        )

    emit(fitted(contract_for(root), slice_text, pointer))


if __name__ == "__main__":
    main()
