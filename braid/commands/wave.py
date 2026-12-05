from pathlib import Path

from braid import ui
from braid.domain import config, plan, seat, worker
from braid.domain.hire import hire
from braid.domain.repo import primary_checkout
from braid.domain.slice import parse
from braid.errors import BraidError
from braid.plugins.base import Source
from braid.plugins.loader import plugin
from braid.run import git

summary = "launch a wave's slices, no more workers at once than max_workers; skips what is landed or launched"
USAGE = "usage: braid wave <feature> [<n>] [--workers N]"


def run(args: list[str]) -> int:
    rest = list(args)
    workers = ""
    if "--workers" in rest:
        at = rest.index("--workers")
        workers = rest[at + 1] if at + 1 < len(rest) else ""
        if not workers.isdigit() or int(workers) < 1:
            raise BraidError(f"--workers takes a number above 0 — {USAGE}")
        del rest[at : at + 2]
    if not 1 <= len(rest) <= 2 or any(arg.startswith("-") for arg in rest) or (len(rest) == 2 and not rest[1].isdigit()):
        raise BraidError(USAGE)
    feature = rest[0]

    here = Path(git("rev-parse", "--show-toplevel"))
    checkout = primary_checkout(here) or here
    settings = config.load(here)
    capacity = int(workers or settings.get("max_workers"))
    source = plugin(Source, settings.get("source"))
    slices = {s.id: s for s in (parse(slice_id, source.read(feature, slice_id)) for slice_id in source.slices(feature))}
    planned = plan.waves(list(slices.values()))
    hired = worker.hired(checkout)
    launched = {w.slice for w in hired if w.feature == feature}
    landed = worker.landed_slices(here, feature, hired)

    number = int(rest[1]) if len(rest) == 2 else _first_open(planned, launched | landed)
    if len(rest) == 1 and number > len(planned):
        ui.result(f"nothing to launch: every slice of {feature} is launched or landed")
        return 0
    if not 1 <= number <= len(planned):
        raise BraidError(f"no wave {number}: {feature} has {len(planned)} waves — " + "; ".join(plan.lines(planned)))
    wave = planned[number - 1]

    # Launched early, a worker starts from a branch without the code its slice is built on.
    missing = [f"{s} needs {b}" for s in wave for b in slices[s].blocked_by if b not in landed]
    if missing:
        raise BraidError(f"wave {number} is built on slices that have not landed: {', '.join(missing)} — land them first")

    todo: list[str] = []
    for slice_id in wave:
        if slice_id in landed:
            ui.result(f"{slice_id}: already landed, skipped")
        elif slice_id in launched:
            ui.result(f"{slice_id}: already launched, skipped — braid status says where it is")
        else:
            todo.append(slice_id)

    # Workers of any feature share the machine; a stale one may still be running, so it holds its slot.
    busy = sum(1 for _, state in worker.states(hired) if state not in worker.STOPPED)
    free = max(capacity - busy, 0)
    failed = 0
    for slice_id in todo[:free]:
        try:
            work, hired = hire(here, feature, slice_id)
            ui.result(seat.line(work))
            ui.result(f"{hired.branch} at {hired.worktree}, in {hired.launcher}")
        except BraidError as e:
            ui.error(f"{slice_id} did not launch: {e}")
            failed += 1
    queued = todo[free:]
    if queued:
        ui.result(f"{len(queued)} waiting for a slot: {', '.join(queued)} — run braid wave {feature} {number} again once braid wait returns")
    return 1 if failed else 0


def _first_open(planned: list[list[str]], taken: set[str]) -> int:
    """The first wave with a slice neither launched nor landed; past the last when every slice is."""
    return next((n for n, wave in enumerate(planned, 1) if any(s not in taken for s in wave)), len(planned) + 1)
