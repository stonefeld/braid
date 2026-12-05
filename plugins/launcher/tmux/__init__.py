import shlex
import shutil
from pathlib import Path

from braid import BraidError
from braid.plugins import Launcher
from braid.run import run

api = 1


# One session per worker named after its worktree, so `tmux ls` is a wave view. Targets start with `=`: tmux otherwise matches a prefix.
class Plugin(Launcher):
    def available(self) -> bool:
        return shutil.which("tmux") is not None

    def launch(self, worktree: Path, title: str, command: list[str]) -> None:
        run("tmux", "new-session", "-d", "-s", title, "-c", str(worktree), "bash", "-lc", shlex.join(command))

    def forget(self, worktree: Path) -> None:
        try:
            run("tmux", "kill-session", "-t", f"={worktree.name}")
        except BraidError:
            pass

    def send(self, worktree: Path, text: str) -> None:
        target = f"={worktree.name}:"
        run("tmux", "send-keys", "-t", target, "-l", "--", text)
        run("tmux", "send-keys", "-t", target, "Enter")
