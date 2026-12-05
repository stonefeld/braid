import re
from pathlib import Path
from typing import Optional

from braid.domain import config
from braid.errors import BraidError
from braid.plugins.base import Source
from braid.run import git

api = 1
NOT_SLICES = ("prd", "plan", "README")
FEATURE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


class Files(Source):
    """Slices as markdown in <folder>/<feature>/ of the checkout braid runs in, the folder named by the team; the plan is plan.md beside them."""

    def __init__(self) -> None:
        # Asked of git and the configuration once: status reads every slice of a feature.
        self._root: Optional[Path] = None

    def slices(self, feature: str) -> list[str]:
        folder = self._folder(feature)
        if not folder.is_dir():
            raise BraidError(f"no feature at {folder} — a feature is a folder, and its slices are the markdown files in it")
        return [path.stem for path in sorted(folder.glob("*.md")) if path.stem not in NOT_SLICES]

    def read(self, feature: str, slice_id: str) -> str:
        path = self._folder(feature) / f"{slice_id}.md"
        if not path.is_file():
            raise BraidError(f"no slice at {path}")
        return path.read_text(encoding="utf-8")

    def plan(self, feature: str) -> str:
        path = self._folder(feature) / "plan.md"
        return path.read_text(encoding="utf-8") if path.is_file() else ""

    def write_plan(self, feature: str, text: str) -> str:
        path = self._folder(feature) / "plan.md"
        path.write_text(text, encoding="utf-8")
        return str(path)

    def remove(self, feature: str) -> str:
        """The whole folder goes: its plan and anything else in it described slices that are now code."""
        folder = self._folder(feature)
        git("rm", "-r", "-q", "--", str(folder), cwd=folder.parent)
        return str(folder)

    def _folder(self, feature: str) -> Path:
        if not FEATURE.fullmatch(feature):
            raise BraidError(f"'{feature}' is not a feature name — letters, digits, '.', '_' or '-'")
        if self._root is None:
            here = Path(git("rev-parse", "--show-toplevel"))
            self._root = here / config.load(here).get("folder", "source")
        return self._root / feature
