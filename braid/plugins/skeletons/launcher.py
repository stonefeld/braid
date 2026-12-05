import shutil
from pathlib import Path

from braid.errors import BraidError
from braid.plugins.base import Launcher

api = 1
NAME = Path(__file__).parent.name


# Every member, required and optional, is documented in braid/plugins/__init__.py.
class Plugin(Launcher):
    def available(self) -> bool:
        return shutil.which(NAME) is not None

    def launch(self, worktree: Path, title: str, command: list[str]) -> None:
        raise BraidError(f"launcher {NAME} cannot launch yet — write launch in {__file__}")
