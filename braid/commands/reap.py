import shutil
from pathlib import Path

from braid import ui
from braid.domain import config, hooks, seat, worker
from braid.domain.feature import forget
from braid.domain.repo import TRUNKS, checked_out, primary_checkout
from braid.errors import BraidError
from braid.plugins.base import Agent, Launcher, Source, supports
from braid.plugins.loader import plugin
from braid.run import git

summary = "tear down a worker whose work has landed, or with --feature a feature whose every slice has"
USAGE = "usage: braid reap [--force] <slice>, braid reap --feature <feature>"


def run(args: list[str]) -> None:
    if "--feature" in args:
        rest = [arg for arg in args if arg != "--feature"]
        if len(rest) != 1 or rest[0].startswith("-"):
            raise BraidError(USAGE)
        _feature(rest[0])
        return

    force = "--force" in args
    rest = [arg for arg in args if arg != "--force"]
    if len(rest) != 1 or rest[0].startswith("-"):
        raise BraidError(USAGE)

    here = Path(git("rev-parse", "--show-toplevel"))
    w = worker.find(here, rest[0])
    checkout = primary_checkout(here) or here
    agent = plugin(Agent, w.agent)
    state = worker.state(w, agent)
    if state not in worker.STOPPED and not force:
        raise BraidError(
            f"{w.slice} is {state}, not stopped — reaping it now kills it mid-turn. Wait for it: braid wait, or stop it: braid reap --force {w.slice}"
        )

    # Recorded first, so nothing that fails below can lose the fact that the slice landed.
    if worker.landed(w):
        git("update-ref", worker.landed_ref(w), w.branch, cwd=checkout)
    else:
        unlanded = int(git("rev-list", "--count", f"{w.base}..{w.branch}", cwd=checkout))
        if not force:
            raise BraidError(_unlanded(w, unlanded))
        ui.result(f"{w.branch}: losing {unlanded} commit{'s' if unlanded != 1 else ''} that are not in {w.base} (--force)")

    report = w.worktree / worker.RUN / "report.md"
    if report.is_file():
        kept = seat.run_folder(checkout) / "reports" / w.feature / f"{w.slice}.md"
        kept.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(report, kept)
        ui.result(f"report kept: {kept}")
    _teardown(w, here, checkout)

    # Forgotten while the worktree still exists: a launcher that owns it removes it then.
    launcher = plugin(Launcher, w.launcher)
    if supports(launcher, "forget"):
        launcher.forget(w.worktree)
    if w.worktree.exists():
        git("worktree", "remove", "--force", str(w.worktree), cwd=checkout)
    git("worktree", "prune", cwd=checkout)
    for emptied in (w.worktree.parent, w.worktree.parent.parent):
        try:
            emptied.rmdir()
        except OSError:
            break
    git("branch", "-D", w.branch, cwd=checkout)
    ui.result(f"reaped {w.slice}")

    # Last, once nothing is still writing to the sessions.
    if supports(agent, "archive"):
        agent.archive(w.worktree, float(w.created))


def _unlanded(w: worker.Worker, unlanded: int) -> str:
    if unlanded == 0:
        return f"{w.branch} has made no commits — there is nothing of it to keep. Drop it: braid reap --force {w.slice}"
    return f"{w.branch} has {unlanded} commits that are not in {w.base} — land it first: braid land {w.slice}, or lose them: braid reap --force {w.slice}"


def _teardown(w: worker.Worker, here: Path, checkout: Path) -> None:
    """The feature's teardown hook undoes what setup made outside the worktree; its failure is said, and never fails a reap."""
    feature = checked_out(here, w.base) or here
    status = hooks.run(feature, "teardown", w.worktree, w.environment())
    if status:
        kept = seat.run_folder(checkout) / "logs" / f"{w.feature}-{w.slice}-teardown.log"
        kept.parent.mkdir(exist_ok=True)
        shutil.copyfile(w.worktree / hooks.LOGS / "teardown.log", kept)
        ui.result(f"the teardown hook exited {status}; its output is in {kept} — undo by hand what it did not")


def _feature(feature: str) -> None:
    """Done when every slice has landed, the gate is green and a required audit says land (ADR 0007); then its slices go (ADR 0003)."""
    here = Path(git("rev-parse", "--show-toplevel"))
    branch = git("rev-parse", "--abbrev-ref", "HEAD", cwd=here)
    if branch in TRUNKS or branch == "HEAD":
        raise BraidError(f"you stand on {branch}, and braid never touches main — check out {feature}'s branch")
    checkout = primary_checkout(here) or here
    settings = config.load(here)

    # Workers first: the teardown-feature hook undoes what a worker may still be using.
    hired = worker.hired(checkout, feature)
    if hired:
        raise BraidError(f"{feature} still has workers: {', '.join(w.slice for w in hired)} — reap each first: braid reap {hired[0].slice}")
    source = plugin(Source, settings.get("source"))
    landed = worker.landed_slices(here, feature, hired)
    missing = [slice_id for slice_id in source.slices(feature) if slice_id not in landed]
    if missing:
        raise BraidError(f"{feature} is not done — not landed: {', '.join(missing)}")
    hooks.check_gate(here, {"BRAID_WORKTREE": str(here), "BRAID_FEATURE": feature})
    if settings.get("audit") == "required":
        audit = here / ".braid" / "run" / "audit.md"
        try:
            verdict = seat.verdict(audit)
        except BraidError as e:
            raise BraidError(f"audit = required: {e} — braid audit {feature}") from None
        if verdict != "land":
            raise BraidError(f"audit = required, and {audit} says verdict: fix — fix its findings on {branch}, then audit again")

    seat.run_folder(here)
    status = hooks.run(here, "teardown-feature", here, {"BRAID_WORKTREE": str(here), "BRAID_FEATURE": feature})
    if status:
        ui.result(f"the teardown-feature hook exited {status}; its output is in {here / hooks.LOGS / 'teardown-feature.log'} — undo by hand what it did not")
    for ref in git("for-each-ref", "--format=%(refname)", f"{worker.LANDED}/{feature}/", cwd=here).split():
        git("update-ref", "-d", ref, cwd=here)
    forget(here, feature)

    if settings.get("keep_slices") == "yes":
        ui.result(f"{feature} is done; keep_slices = yes, so its slices stay")
    elif supports(source, "remove"):
        removed = source.remove(feature)
        git("commit", "-q", "-m", f"chore({feature}): remove its slices", "--", removed, cwd=here)
        ui.result(f"{feature} is done; its slices are removed in {git('rev-parse', '--short', 'HEAD', cwd=here)}, and git keeps them")
    else:
        ui.result(f"{feature} is done; its slices are left for {settings.get('source')} to close")
