from pathlib import Path
from typing import Optional

from braid.domain import worker
from braid.domain.repo import TRUNKS, worktrees
from braid.run import git

# In git's own section for the branch, so it is renamed and deleted with it, and every worktree reads it.
KEY = "braid-feature"


def remember(here: Path, feature: str) -> None:
    """The branch checked out at `here` is `feature`'s from now on; a trunk is no feature's (ADR 0007)."""
    branch = _branch(here)
    if branch:
        git("config", f"branch.{branch}.{KEY}", feature, cwd=here)


def forget(here: Path, feature: str) -> None:
    branch = _branch(here)
    if branch and _remembered(here, branch) == feature:
        git("config", "--unset-all", f"branch.{branch}.{KEY}", cwd=here)


def current(here: Path, workers: list[worker.Worker]) -> Optional[str]:
    """The feature `here` is about: its worker's, its branch's, or the only one whose workers were cut from its branch."""
    if (here / worker.RUN / "worker").is_file():
        return worker.load(here).feature
    branch = _branch(here)
    if not branch:
        return None
    cut = {w.feature for w in workers if w.base == branch}
    return _remembered(here, branch) or (cut.pop() if len(cut) == 1 else None)


def _branch(here: Path) -> str:
    """Empty on a trunk or a detached HEAD."""
    branch = worktrees(here).get(here, "")
    return "" if branch in TRUNKS else branch


def _remembered(here: Path, branch: str) -> str:
    return git("config", "--default", "", "--get", f"branch.{branch}.{KEY}", cwd=here)
