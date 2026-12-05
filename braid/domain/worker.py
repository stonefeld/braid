import hashlib
import os
import re
import time
from pathlib import Path
from typing import NamedTuple, Optional

from braid import BraidError
from braid.plugins import Agent, supports
from braid.run import git

RUN = Path(".braid") / "run"
# Nothing on disk or in the agent's sessions has moved for this long: somebody should go and read it.
STALE_AFTER = 20 * 60
STOPPED = ("done", "done-no-report", "dirty")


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
    turn = agent.turn(worker.worktree, float(worker.created)) if agent and supports(agent, "turn") else None
    newer = turn if turn and turn.at > float(recorded.get("at") or 0) else None

    # A worker sent back to work after it stopped is working, whatever its status said.
    if newer and newer.state == "running":
        return "working"
    if (run / "ask.md").is_file():
        return "asking"
    if newer and newer.state == "ended":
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
