# Stop, as `worker_stop.py <worktree>`: the worktree is the registration's, never the payload's cwd, which is wherever the
# worker last cd'd to. Records how it stopped in .braid/run/status, and pushes back once on uncommitted work.

import json
import sys
import time
from pathlib import Path
from typing import cast

from braid import BraidError, ui
from braid.run import git

RUN = ".braid/run"
UNCOMMITTED = (
    "You have uncommitted changes. The orchestrator rebases your branch and never sees your working tree, so anything left "
    f"uncommitted is lost. Commit everything, then write {RUN}/report.md with what you did, what you verified, and anything the orchestrator needs to know."
)


def main(worktree: Path, payload: dict[str, object]) -> None:
    branch = _git(worktree, "rev-parse", "--abbrev-ref", "HEAD")
    head = _git(worktree, "rev-parse", "--short", "HEAD")
    # .braid/ is excluded here, not left to .gitignore: it holds the report and this status, which a worker writes by finishing.
    dirty = bool(_git(worktree, "status", "--porcelain", "--", ":!.braid"))

    if dirty:
        state = "dirty"
    elif (worktree / RUN / "report.md").is_file():
        state = "done"
    else:
        state = "done-no-report"
    status = worktree / RUN / "status"
    status.parent.mkdir(parents=True, exist_ok=True)
    status.write_text(f"state={state}\nbranch={branch}\nhead={head}\nat={int(time.time())}\n", encoding="utf-8")

    # stop_hook_active: this turn was already pushed back once, and blocking again would loop.
    if dirty and not payload.get("stop_hook_active"):
        ui.result(json.dumps({"decision": "block", "reason": UNCOMMITTED}))


def _git(worktree: Path, *args: str) -> str:
    try:
        return git(*args, cwd=worktree)
    except BraidError:
        return ""


def _payload() -> dict[str, object]:
    try:
        payload = cast(object, json.load(sys.stdin))
    except ValueError:
        return {}
    return cast("dict[str, object]", payload) if isinstance(payload, dict) else {}


if __name__ == "__main__":
    main(Path(sys.argv[1]), _payload())
