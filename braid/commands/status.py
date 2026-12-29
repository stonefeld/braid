from pathlib import Path
from typing import Optional

from braid import ui
from braid.domain import config, plan, worker
from braid.domain.feature import current
from braid.domain.repo import checked_out, primary_checkout
from braid.domain.slice import parse
from braid.errors import BraidError
from braid.plugins.base import Source
from braid.plugins.loader import plugin
from braid.run import git

summary = "where this branch's feature is: its workers, its waves, and what to run next and why"
USAGE = "usage: braid status [<feature>]"


def run(args: list[str]) -> None:
    if len(args) > 1 or any(arg.startswith("-") for arg in args):
        raise BraidError(USAGE)
    checkout = primary_checkout()
    if not checkout:
        raise BraidError("not in a git repository — braid status runs in a feature's checkout")
    here = Path(git("rev-parse", "--show-toplevel"))
    hired = worker.hired(checkout)
    feature = args[0] if args else current(here, hired)
    states = worker.states([w for w in hired if feature in (None, w.feature)])

    if feature:
        ui.result(f"feature {feature}")
    for line in worker.table(states):
        ui.result(line)
    if not feature:
        ui.result("this branch has no feature — name one: braid status <feature>. A feature's own branch knows it from braid plan, spawn, wave or orchestrate")
        return

    # What has landed is asked of the feature's branch, which a worker's worktree does not stand on.
    if (here / worker.RUN / "worker").is_file():
        here = checked_out(here, worker.load(here).base) or here
    _next(here, checkout, feature, states)


def _next(here: Path, checkout: Path, feature: str, states: list[tuple[worker.Worker, str]]) -> None:
    """What the old `braid next` said, derived each time from the slices, the workers and git (ADR 0006)."""
    source = plugin(Source, config.load(checkout).get("source"))
    planned = plan.waves([parse(slice_id, source.read(feature, slice_id)) for slice_id in source.slices(feature)])
    landed = worker.landed_slices(here, feature, [w for w, _ in states])
    held = {w.slice: state for w, state in states if w.feature == feature}

    kinds: dict[str, list[str]] = {"landed": [], "ready": [], "working": [], "waiting": [], "todo": []}
    first_todo: Optional[int] = None
    ui.result()
    for number, wave in enumerate(planned, 1):
        counts: dict[str, int] = {}
        for slice_id in wave:
            kind = _kind(slice_id, landed, held)
            kinds[kind].append(slice_id)
            counts[kind] = counts.get(kind, 0) + 1
            if kind == "todo" and first_todo is None:
                first_todo = number
        ui.result(f"wave {number}: " + ", ".join(f"{n} {kind}" for kind, n in counts.items()))

    ui.result()
    reap = [slice_id for slice_id in kinds["landed"] if slice_id in held]
    working = [slice_id for slice_id, state in held.items() if state == "working"]
    if working:
        ui.result(f"{len(working)} working: {', '.join(working)}")
        ui.result("next → braid wait")
    elif kinds["waiting"]:
        ui.result(f"{len(kinds['waiting'])} waiting on someone to read them: {', '.join(kinds['waiting'])}")
        ui.result("next → read the .braid/run/ask.md or session.log in their worktrees")
    elif kinds["ready"]:
        ui.result(f"{len(kinds['ready'])} stopped and not landed: {', '.join(kinds['ready'])} — judge each against its diff, not its report")
        ui.result(f"next → braid land {kinds['ready'][0]}")
    elif reap:
        ui.result(f"{len(reap)} landed and still holding a worktree: {', '.join(reap)}")
        ui.result(f"next → braid reap {reap[0]}")
    elif first_todo is not None:
        ui.result(f"{len(kinds['todo'])} not started")
        ui.result(f"next → braid wave {feature} {first_todo}")
    elif not planned and not landed:
        ui.result(f"{feature} has no slices yet")
        ui.result(f"next → braid design {feature}")
    else:
        ui.result(f"every slice of {feature} has landed")
        ui.result(f"next → braid audit {feature}, then braid reap --feature {feature}")


def _kind(slice_id: str, landed: set[str], held: dict[str, str]) -> str:
    """Landed is asked first: a worker whose work is in the branch is done, whether or not its worktree is still there."""
    if slice_id in landed:
        return "landed"
    if slice_id not in held:
        return "todo"
    if held[slice_id] == "working":
        return "working"
    return "ready" if held[slice_id] in worker.STOPPED else "waiting"
