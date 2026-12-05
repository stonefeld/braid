import shlex
from pathlib import Path

from braid.plugins.base import Launcher
from braid.run import run

api = 1
# Backgrounded by a shell that exits at once, so the worker outlives braid and nothing holds braid's pipes.
DETACH = 'nohup bash -lc "$1" >"$2" 2>&1 </dev/null &'


# The floor: always works, and .braid/run/session.log is a real place to look.
class Plugin(Launcher):
    headless = True

    def available(self) -> bool:
        return True

    def launch(self, worktree: Path, title: str, command: list[str]) -> None:
        run("bash", "-c", DETACH, "bash", shlex.join(command), str(worktree / ".braid" / "run" / "session.log"), cwd=worktree)
