import shlex
import shutil
from pathlib import Path

from braid.errors import BraidError
from braid.plugins.base import Launcher
from braid.run import run

api = 1


# One session per worker, named after its worktree so forget and send find it again; `tmux ls` is a wave view.
class Plugin(Launcher):
    def available(self) -> bool:
        return shutil.which("tmux") is not None

    def launch(self, worktree: Path, title: str, command: list[str]) -> None:
        run("tmux", "new-session", "-d", "-s", _session(worktree), "-c", str(worktree), "bash", "-lc", shlex.join(command))

    def forget(self, worktree: Path) -> None:
        try:
            run("tmux", "kill-session", "-t", f"={_session(worktree)}")
        except BraidError:
            pass

    def send(self, worktree: Path, text: str) -> None:
        target = f"={_session(worktree)}:"
        run("tmux", "send-keys", "-t", target, "-l", "--", text)
        run("tmux", "send-keys", "-t", target, "Enter")


def _session(worktree: Path) -> str:
    """The feature and the slice, which worktrees are named after; tmux turns '.' and ':' into '_' itself."""
    # Targets start with `=`: tmux otherwise matches a prefix, and agent-02-api would find agent-02-api-tests.
    return f"{worktree.parent.name}-{worktree.name}".replace(".", "_").replace(":", "_")
