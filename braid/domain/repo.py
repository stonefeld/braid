from pathlib import Path
from typing import Optional

from braid.errors import BraidError
from braid.run import git

# What braid never commits to (ADR 0007).
TRUNKS = ("main", "master")


def primary_checkout(cwd: Optional[Path] = None) -> Optional[Path]:
    here = cwd or Path.cwd()
    try:
        common = git("rev-parse", "--git-common-dir", cwd=here)
    except BraidError:
        return None
    return (here / common).resolve().parent


def worktrees(cwd: Path) -> dict[Path, str]:
    """Every worktree of the repository, and the branch checked out in it: empty when its HEAD is detached."""
    found: dict[Path, str] = {}
    path = None
    for line in git("worktree", "list", "--porcelain", cwd=cwd).splitlines():
        name, _, value = line.partition(" ")
        if name == "worktree":
            path = Path(value)
            found[path] = ""
        elif name == "branch" and path:
            found[path] = value.removeprefix("refs/heads/")
    return found


def checked_out(cwd: Path, branch: str) -> Optional[Path]:
    """The worktree `branch` is checked out in, if any."""
    return next((path for path, name in worktrees(cwd).items() if name == branch), None)
