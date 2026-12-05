import shutil
from pathlib import Path
from typing import Optional

from braid.plugins.base import Agent

api = 1
NAME = Path(__file__).parent.name


# Every member, required and optional, is documented in braid/plugins/base.py.
class Plugin(Agent):
    def available(self) -> bool:
        return shutil.which(NAME) is not None

    def command(self, worktree: Optional[Path], prompt: str, model: Optional[str], effort: Optional[str]) -> list[str]:
        return [NAME, *(["--model", model] if model else []), prompt]
