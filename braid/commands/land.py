from pathlib import Path
from typing import Optional

from braid import ui
from braid.domain import config, hooks, seat, worker
from braid.domain.repo import checked_out
from braid.errors import BraidError
from braid.plugins.base import Agent
from braid.plugins.loader import plugin
from braid.run import git

summary = "rebase a finished worker onto its feature branch, fast-forward it, then run the gate"
USAGE = "usage: braid land [--force] <slice>, braid land --continue <slice>, braid land --abort <slice>"
CONFLICT = 2
RED = 5
# The feature branch's head before this landing, which undoes all of it whatever it brought.
BEFORE = "landing"


def run(args: list[str]) -> Optional[int]:
    flags = [arg for arg in args if arg.startswith("-")]
    rest = [arg for arg in args if not arg.startswith("-")]
    if len(rest) != 1 or len(flags) > 1 or not set(flags) <= {"--force", "--continue", "--abort"}:
        raise BraidError(USAGE)
    mode = flags[0] if flags else ""

    here = Path(git("rev-parse", "--show-toplevel"))
    w = worker.find(here, rest[0])
    if mode == "--abort":
        _abort(w)
        return None

    feature = _checkout(here, w.base)
    if mode == "--continue":
        _resume(w)
    else:
        _refuse(w, here, feature, mode == "--force")
        (w.worktree / worker.RUN / BEFORE).write_text(git("rev-parse", w.base, cwd=feature) + "\n", encoding="utf-8")
        ui.result(f"rebasing {w.branch} onto {w.base}")
    if not _rebased(w, "--continue" if mode == "--continue" else w.base):
        return _conflict(w)

    before = (w.worktree / worker.RUN / BEFORE).read_text(encoding="utf-8").strip()
    git("merge", "--ff-only", "-q", w.branch, cwd=feature)
    (w.worktree / worker.RUN / BEFORE).unlink()
    ui.result(f"{w.base} is at {git('rev-parse', '--short', 'HEAD', cwd=feature)}")
    try:
        hooks.check_gate(feature, {"BRAID_WORKTREE": str(feature)})
    except BraidError as e:
        ui.result(f"{e}\n{w.base} is red since landing {w.slice}. Fix it there in its own commit, or undo this landing, all of it:")
        ui.result(f"  git -C {feature} reset --hard {before}")
        return RED

    git("update-ref", worker.landed_ref(w), w.branch, cwd=feature)
    ui.result(f"landed {w.slice}; the gate is green — next: braid reap {w.slice}")
    return None


def _checkout(here: Path, base: str) -> Path:
    """Where the worker's base is checked out: the gate runs on it there."""
    found = checked_out(here, base)
    if found is None:
        raise BraidError(f"{base} is not checked out anywhere — check it out: landing fast-forwards it and runs the gate on it")
    return found


def _refuse(w: worker.Worker, here: Path, feature: Path, force: bool) -> None:
    """Everything that stops a landing, asked before anything moves."""
    standing = git("rev-parse", "--abbrev-ref", "HEAD", cwd=here)
    if standing != w.base and not force:
        raise BraidError(
            f"{w.slice} was cut from {w.base}, and you stand on {standing} — check out {w.base}, or land it on {w.base} anyway: braid land --force {w.slice}"
        )
    hooks.gate(feature)
    if _rebasing(w):
        raise BraidError(f"a rebase is already in progress in {w.worktree} — braid land --continue {w.slice}, or braid land --abort {w.slice}")

    state = worker.state(w, plugin(Agent, w.agent))
    if state not in worker.STOPPED:
        raise BraidError(f"{w.slice} is {state}, not stopped — what is on its branch is not all of it yet: braid wait")
    dirty = git("status", "--porcelain", cwd=w.worktree)
    if dirty:
        raise BraidError(f"{w.branch} has uncommitted changes a rebase would strand: {dirty} — send the worker back to commit them")
    leaked = worker.leaked(w)
    if leaked:
        raise BraidError(
            f"{w.branch} carries braid's run folder: {', '.join(leaked)} — git rm -r --cached {worker.RUN}, amend or rebase it out of every commit, land again"
        )

    if config.load(here).get("review") == "required":
        review = w.worktree / worker.RUN / "review.md"
        try:
            verdict = seat.verdict(review)
        except BraidError as e:
            raise BraidError(f"review = required: {e} — braid review {w.worktree}") from None
        if verdict != "land":
            raise BraidError(f"review = required, and {review} says verdict: fix — send its findings back to the worker")
    if git("rev-list", "--count", f"{w.base}..{w.branch}", cwd=w.worktree) == "0":
        raise BraidError(f"{w.branch} has no commits {w.base} does not — nothing to land")


def _resume(w: worker.Worker) -> None:
    if not _rebasing(w):
        raise BraidError(f"no landing of {w.slice} to continue — braid land {w.slice}")
    unmerged = git("diff", "--name-only", "--diff-filter=U", cwd=w.worktree)
    if unmerged:
        raise BraidError(f"still unmerged in {w.worktree}: {', '.join(unmerged.splitlines())} — resolve them and git add them first")


def _abort(w: worker.Worker) -> None:
    if not _rebasing(w):
        raise BraidError(f"no landing of {w.slice} to abort")
    git("rebase", "--abort", cwd=w.worktree)
    (w.worktree / worker.RUN / BEFORE).unlink(missing_ok=True)
    ui.result(f"aborted — {w.branch} is back where it was")


def _rebased(w: worker.Worker, onto: str) -> bool:
    """False when the rebase stopped on a conflict, which is left in place in the worker's worktree."""
    try:
        # An editor would hang a command nobody is watching.
        git("-c", "core.editor=true", "rebase", onto, cwd=w.worktree)
    except BraidError:
        if not _rebasing(w):
            raise
        return False
    return True


def _rebasing(w: worker.Worker) -> bool:
    for name in ("rebase-merge", "rebase-apply"):
        if Path(git("rev-parse", "--path-format=absolute", "--git-path", name, cwd=w.worktree)).is_dir():
            return True
    return False


def _conflict(w: worker.Worker) -> int:
    unmerged = git("diff", "--name-only", "--diff-filter=U", cwd=w.worktree)
    ui.result(f"the rebase of {w.branch} stopped on a conflict, in its worktree {w.worktree}:")
    for path in unmerged.splitlines():
        ui.result(f"  {path}")
    ui.result(f"resolve it there, git add, then: braid land --continue {w.slice}")
    ui.result(f"or give this one up: braid land --abort {w.slice}")
    return CONFLICT
