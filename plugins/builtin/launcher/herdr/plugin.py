import json
import shlex
import shutil
from pathlib import Path
from typing import Optional, cast

from braid.errors import BraidError
from braid.plugins.base import Launcher
from braid.run import run

api = 1


class Plugin(Launcher):
    def available(self) -> bool:
        # The probe is the call braid depends on: a version number cannot say this response changed shape.
        return shutil.which("herdr") is not None and _panes() is not None

    def launch(self, worktree: Path, title: str, command: list[str]) -> None:
        run("herdr", "workspace", "create", "--cwd", str(worktree), "--label", title, "--no-focus")

        free = [p.get("pane_id") for p in _panes() or [] if p.get("cwd") == str(worktree) and not p.get("agent")]
        if not free or not isinstance(free[0], str):
            raise BraidError(f"herdr pane list: no free herdr pane in {worktree}")

        run("herdr", "pane", "run", free[0], shlex.join(command))


def _panes() -> Optional[list[dict[str, object]]]:
    """herdr's panes, or None when `herdr pane list` fails or answers in a shape braid does not know."""
    try:
        panes: object = json.loads(run("herdr", "pane", "list"))["result"]["panes"]
    except (BraidError, ValueError, KeyError, TypeError):
        return None
    if not isinstance(panes, list):
        return None
    return [cast("dict[str, object]", p) for p in cast("list[object]", panes) if isinstance(p, dict)]
