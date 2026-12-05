import hashlib
import os
import re
import time
from pathlib import Path
from typing import NamedTuple, Optional

from braid.domain.repo import worktrees
from braid.errors import BraidError
from braid.plugins.base import Agent, supports
from braid.plugins.loader import plugin
from braid.run import git

RUN = Path(".braid") / "run"
# Nothing on disk or in the agent's sessions has moved for this long: somebody should go and read it.
STALE_AFTER = 20 * 60
STOPPED = ("done", "done-no-report", "dirty")
LANDED = "refs/braid/landed"


class Worker(NamedTuple):
    """What spawn recorded in the worktree's .braid/run/worker, one `key=value` a line."""

    worktree: Path
    feature: str
    slice: str
    branch: str
    base: str
    base_sha: str
    key: str
    needs_setup: str
    agent: str
    model: str
    effort: str
    launcher: str
    created: str

    def environment(self) -> dict[str, str]:
        """What every hook of this worker runs with (ADR 0002)."""
        return {
            "BRAID_WORKTREE": str(self.worktree),
            "BRAID_FEATURE": self.feature,
            "BRAID_SLICE": self.slice,
            "BRAID_BASE": self.base,
            "BRAID_BASE_SHA": self.base_sha,
            "BRAID_WORKER_KEY": self.key,
            "BRAID_NEEDS_SETUP": self.needs_setup,
        }


def place(checkout: Path, feature: str, slice_id: str) -> tuple[str, Path]:
    """The worker's branch, and its worktree: outside every checkout, so no tool of the project scans it."""
    worktree = Path(os.environ["HOME"]) / ".braid" / "worktrees" / checkout.name / feature / slice_id
    return f"worker/{feature}/{slice_id}", worktree


def key(checkout: Path, feature: str, slice_id: str) -> str:
    """Short, unique on this machine, and a database name nothing has to quote."""
    readable = re.sub(r"[^a-z0-9]+", "_", slice_id.lower()).strip("_")[:20].rstrip("_")
    digest = hashlib.sha1(f"{checkout}\0{feature}\0{slice_id}".encode()).hexdigest()[:6]
    return "_".join(part for part in ("braid", readable, digest) if part)


def save(worker: Worker) -> None:
    fields = worker._asdict()
    del fields["worktree"]
    (worker.worktree / RUN / "worker").write_text("".join(f"{k}={v}\n" for k, v in fields.items()), encoding="utf-8")


def load(worktree: Path) -> Worker:
    path = worktree / RUN / "worker"
    if not path.is_file():
        raise BraidError(f"{worktree} is not a worker's worktree — it has no {RUN}/worker")
    fields = _fields(path)
    missing = [name for name in Worker._fields[1:] if name not in fields]
    if missing:
        raise BraidError(f"{path} lacks {', '.join(missing)} — braid spawn wrote it, and nothing else should")
    return Worker(worktree, *(fields[name] for name in Worker._fields[1:]))


def find(checkout: Path, slice_id: str) -> Worker:
    """The worker on `slice_id`; when two features have one, the one cut from the branch checked out here."""
    found = [load(path) for path in worktrees(checkout) if (path / RUN / "worker").is_file()]
    matching = [w for w in found if w.slice == slice_id]
    if len(matching) > 1:
        here = git("rev-parse", "--abbrev-ref", "HEAD", cwd=checkout)
        matching = [w for w in matching if w.base == here] or matching

    if not matching:
        raise BraidError(f"no worker on slice '{slice_id}'")
    if len(matching) > 1:
        bases = ", ".join(w.base for w in matching)
        raise BraidError(f"{len(matching)} workers on slice '{slice_id}', cut from {bases} — check out the one you mean")
    return matching[0]


def landed_ref(worker: Worker) -> str:
    """Filed under the feature, so another feature's slice of the same id is not read as landed."""
    return f"{LANDED}/{worker.feature}/{worker.slice}"


def landed(worker: Worker) -> bool:
    """Marked landed, or with commits of its own that are all in its base already."""
    if git("for-each-ref", landed_ref(worker), cwd=worker.worktree):
        return True
    # A branch still on the commit it was cut from is in its base too, and has landed nothing.
    if git("rev-parse", worker.branch, cwd=worker.worktree) == worker.base_sha:
        return False
    try:
        git("merge-base", "--is-ancestor", worker.branch, worker.base, cwd=worker.worktree)
    except BraidError:
        return False
    return True


def hired(checkout: Path, feature: str = "*") -> list[Worker]:
    """Every worker spawned off `checkout`, read off disk so listing them starts no process."""
    root = place(checkout, feature, "*")[1].parents[1]
    return [load(path.parents[2]) for path in sorted(root.glob(f"{feature}/*/{RUN}/worker"))]


def states(workers: list[Worker]) -> list[tuple[Worker, str]]:
    """Each worker's state, its agent loaded once per name: a lookup is a process. An agent that cannot load leaves the status file."""
    agents: dict[str, Optional[Agent]] = {}
    found: list[tuple[Worker, str]] = []
    for w in workers:
        if w.agent not in agents:
            try:
                agents[w.agent] = plugin(Agent, w.agent)
            except BraidError:
                agents[w.agent] = None
        found.append((w, state(w, agents[w.agent])))
    return found


def landed_slices(here: Path, feature: str, workers: list[Worker]) -> set[str]:
    """The feature's slices marked landed, or whose worker has commits and all of them in the branch checked out at `here`."""
    marked = git("for-each-ref", "--format=%(refname:lstrip=4)", f"{LANDED}/{feature}/", cwd=here).split()
    merged = git("for-each-ref", "--merged=HEAD", "--format=%(refname:lstrip=4) %(objectname)", f"refs/heads/worker/{feature}/", cwd=here)
    # A branch still on the commit it was cut from is merged too, and has built nothing.
    cut = {w.slice: w.base_sha for w in workers if w.feature == feature}
    pairs = (line.split() for line in merged.splitlines())
    return {*marked, *(slice_id for slice_id, sha in pairs if slice_id in cut and cut[slice_id] != sha)}


def overlap(workers: list[Worker]) -> dict[str, list[str]]:
    """Files that two workers cut from the same branch have both changed: where landing the second will conflict."""
    shared: dict[str, list[str]] = {}
    for base in sorted({w.base for w in workers}):
        slices = {w.branch: w.slice for w in workers if w.base == base}
        # One process for every worker on this base; ^base leaves out what has already landed on it.
        log = git("log", "--source", "--name-only", "--format=>%S", f"^{base}", *slices, cwd=workers[0].worktree)

        touched: dict[str, list[str]] = {}
        current = ""
        for line in log.splitlines():
            if line.startswith(">"):
                current = slices.get(line[1:].removeprefix("refs/heads/"), "")
            elif line and current and current not in touched.setdefault(line, []):
                touched[line].append(current)
        shared.update({path: sorted(names) for path, names in touched.items() if len(names) > 1})
    return dict(sorted(shared.items()))


def table(states: list[tuple[Worker, str]]) -> list[str]:
    """Each worker's state, then the files two of them both changed."""
    lines = [f"  {state:<15} {w.branch:<40} {w.worktree}" for w, state in states] or ["no workers"]
    shared = overlap([w for w, _ in states])
    if shared:
        lines.append("\noverlap — these workers changed the same file; land them in one order and expect the second to conflict:")
    for path, slices in shared.items():
        lines.append(f"  {path:<40} {', '.join(slices)}")
    return lines


def settled(worktree: Path) -> str:
    """What a stopped worker is, asked of git now. Uncommitted work outranks a report, which a rebase would make a lie."""
    if git("status", "--porcelain", cwd=worktree):
        return "dirty"
    return "done" if (worktree / RUN / "report.md").is_file() else "done-no-report"


def finish(worktree: Path) -> str:
    """Record how the worker stopped in its status; run when its agent exits, however that happened."""
    state = settled(worktree)
    branch = git("rev-parse", "--abbrev-ref", "HEAD", cwd=worktree)
    head = git("rev-parse", "--short", "HEAD", cwd=worktree)

    status = worktree / RUN / "status"
    status.parent.mkdir(parents=True, exist_ok=True)
    status.write_text(f"state={state}\nbranch={branch}\nhead={head}\nat={int(time.time())}\n", encoding="utf-8")
    return state


def state(worker: Worker, agent: Optional[Agent]) -> str:
    """working, asking, done, done-no-report, dirty or stale; the agent's own turns outrank an older status."""
    run = worker.worktree / RUN
    recorded = _fields(run / "status")
    since = float(recorded.get("at") or 0)
    turn = agent.turn(worker.worktree, float(worker.created)) if agent and supports(agent, "turn") else None
    # A turn still writing after the status was recorded is not over, whatever that status said:
    # the worker was sent back to work, or ran finish before it was done.
    running = turn is not None and turn.state == "running" and turn.moved >= since

    if running:
        return "working"
    if (run / "ask.md").is_file():
        return "asking"
    if turn and turn.state == "ended" and turn.at > since:
        return settled(worker.worktree)
    if recorded.get("state") in STOPPED:
        return recorded["state"]

    moved = max([turn.moved if turn else 0.0, *_moved(worker.worktree)])
    return "stale" if time.time() - moved > STALE_AFTER else "working"


def leaked(worker: Worker) -> list[str]:
    """The files of braid's run folder the worker's commits carry, which landing would put on the feature branch for good."""
    return git("diff", "--name-only", f"{worker.base_sha}...HEAD", "--", str(RUN), cwd=worker.worktree).splitlines()


def _fields(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    pairs = (line.partition("=") for line in path.read_text(encoding="utf-8").splitlines())
    return {name: value for name, equals, value in pairs if equals}


def _moved(worktree: Path) -> list[float]:
    """When the run folder, its logs and the git index last changed: read off disk, so status starts no process for it."""
    dot = worktree / ".git"
    git_dir = worktree / dot.read_text().partition("gitdir:")[2].strip() if dot.is_file() else dot
    run = worktree / RUN
    times: list[float] = []
    for path in [run, *run.glob("*"), *run.glob("logs/*"), git_dir / "index"]:
        try:
            times.append(path.stat().st_mtime)
        except OSError:
            pass
    return times
