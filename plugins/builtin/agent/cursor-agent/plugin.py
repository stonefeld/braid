import shutil
from pathlib import Path
from typing import Optional

from braid.plugins.base import Agent

api = 1
BINARY = "cursor-agent"
# --force lets the worker's shell run the verify command; --trust answers the workspace prompt, which nobody answers in a detached run.
INTERACTIVE = ["--force"]
HEADLESS = ["-p", "--force", "--trust"]


class Plugin(Agent):
    skill_prefix = "/"

    def available(self) -> bool:
        return shutil.which(BINARY) is not None

    def command(self, worktree: Optional[Path], prompt: str, model: Optional[str], effort: Optional[str]) -> list[str]:
        return [BINARY, *INTERACTIVE, *(["--model", model] if model else []), prompt]

    def headless_command(self, worktree: Optional[Path], prompt: str, model: Optional[str], effort: Optional[str]) -> list[str]:
        return [BINARY, *HEADLESS, *(["--model", model] if model else []), prompt]
