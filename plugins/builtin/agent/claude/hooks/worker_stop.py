# Stop, as `worker_stop.py <worktree>`: the worktree is the registration's, never the payload's cwd, which is wherever the
# worker last cd'd to. Records how it stopped in .braid/run/status, and pushes back once on uncommitted work.

import json
import sys
from pathlib import Path
from typing import cast

from braid import ui
from braid.domain import worker
from braid.errors import BraidError

RUN = ".braid/run"
UNCOMMITTED = (
    "You have uncommitted changes. The orchestrator rebases your branch and never sees your working tree, so anything left "
    f"uncommitted is lost. Commit everything, then write {RUN}/report.md with what you did, what you verified, and anything the orchestrator needs to know."
)


def main(worktree: Path, payload: dict[str, object]) -> None:
    try:
        # stop_hook_active: this turn was already pushed back once, and blocking again would loop.
        if worker.settled(worktree) == "dirty" and not payload.get("stop_hook_active"):
            # Sent back to work, so no stopped state is recorded: braid wait would take it as finished.
            ui.result(json.dumps({"decision": "block", "reason": UNCOMMITTED}))
            return
        worker.finish(worktree)
    except BraidError:
        return


def _payload() -> dict[str, object]:
    try:
        payload = cast(object, json.load(sys.stdin))
    except ValueError:
        return {}
    return cast("dict[str, object]", payload) if isinstance(payload, dict) else {}


if __name__ == "__main__":
    main(Path(sys.argv[1]), _payload())
