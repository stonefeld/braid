import shlex
import shutil
import sys
import time
from pathlib import Path

import braid
from braid import BraidError, ui
from braid.domain import config, hooks, seat, worker
from braid.domain.repo import primary_checkout
from braid.domain.slice import parse
from braid.plugins import Launcher, Source, supports
from braid.plugins.loader import plugin
from braid.run import git

summary = "start a worker on one slice: its branch and worktree off the branch you stand on, its setup hook, its agent"
USAGE = "usage: braid spawn <feature> <slice>"
ROOT = Path(braid.__file__).resolve().parents[1]
CONTRACT = ROOT / "docs" / "worker-contract.md"
SEPARATOR = "\n\n---\n\n"
# What a worker runs when it is done, and what braid runs after its agent exits, so a crash still reads as stopped.
FINISH = "#!/bin/sh\nexec {python} -I -c {code} {root} {worktree}\n"
FINISH_CODE = (
    "import sys; sys.path.insert(0, sys.argv[1]); from pathlib import Path; "
    "from braid import ui; from braid.domain import worker; ui.result(worker.finish(Path(sys.argv[2])))"
)

# Refuses every push from the worker, whatever its agent; --no-verify gets past it, which is for a person who means it.
PRE_PUSH = """#!/bin/sh
cat >&2 <<'MSG'
Workers do not push. Commit, write .braid/run/report.md and run .braid/run/finish:
the orchestrator lands your branch, and everything remote is the human's call.
MSG
exit 1
"""


def run(args: list[str]) -> None:
    if len(args) != 2 or any(arg.startswith("-") for arg in args):
        raise BraidError(USAGE)
    feature, slice_id = args

    # The checkout stood on is the feature's: its slices, its hooks and its branch are the ones the worker gets.
    here = Path(git("rev-parse", "--show-toplevel"))
    base = _base(here)
    settings = config.load(here)
    text = _slice(plugin(Source, settings.get("source")), feature, slice_id)
    planned = parse(slice_id, text)
    work = seat.resolve(settings, "work", planned.complexity)
    launcher_name = settings.get("launcher")
    launcher = plugin(Launcher, launcher_name)
    hooks.find(here, "setup")
    ui.result(seat.line(work))

    checkout = primary_checkout(here) or here
    branch, worktree = worker.place(checkout, feature, slice_id)
    if worktree.exists():
        raise BraidError(f"{worktree} already exists — reap the worker first")
    worktree.parent.mkdir(parents=True, exist_ok=True)
    git("worktree", "add", "-q", "-b", branch, str(worktree), base, cwd=here)

    hired = worker.Worker(
        worktree,
        feature,
        slice_id,
        branch,
        base,
        git("rev-parse", base, cwd=here),
        worker.key(checkout, feature, slice_id),
        "yes" if planned.setup else "no",
        work.agent_name,
        work.model or "",
        work.effort or "",
        launcher_name,
        str(time.time()),
    )
    # Anything that fails from here leaves a worktree that blocks the retry, so it is undone and the command can simply be run again.
    try:
        _ready(hired, here, text, work)
        launcher.launch(worktree, branch, ["sh", "-c", '"$@"; exec "$0"', str(worktree / worker.RUN / "finish"), *_command(hired, work, launcher)])
    except BraidError:
        _unwind(hired, here)
        raise
    ui.result(f"{branch} at {worktree}, in {launcher_name}")


def _base(here: Path) -> str:
    if (here / worker.RUN / "worker").is_file():
        raise BraidError(f"{here} is a worker's worktree — spawn from the feature's branch")
    branch = git("rev-parse", "--abbrev-ref", "HEAD", cwd=here)
    if branch == "HEAD":
        raise BraidError("HEAD is detached — check out the feature's branch, which workers are cut from")
    return branch


def _slice(source: Source, feature: str, slice_id: str) -> str:
    ids = source.slices(feature)
    if not ids:
        raise BraidError(f"feature '{feature}' has no slices yet — braid design {feature} leaves them")
    if slice_id not in ids:
        raise BraidError(f"no slice '{slice_id}' in feature '{feature}' — it has {', '.join(ids)}")
    return source.read(feature, slice_id)


def _ready(hired: worker.Worker, here: Path, text: str, work: seat.Seat) -> None:
    run = seat.run_folder(hired.worktree)
    worker.save(hired)
    (run / "slice.md").write_text(text, encoding="utf-8")
    (run / "contract.md").write_text(CONTRACT.read_text(encoding="utf-8"), encoding="utf-8")
    finish = run / "finish"
    finish.write_text(
        FINISH.format(python=shlex.quote(sys.executable), code=shlex.quote(FINISH_CODE), root=shlex.quote(str(ROOT)), worktree=shlex.quote(str(hired.worktree)))
    )
    finish.chmod(0o755)
    _guard(hired.worktree)
    if supports(work.agent, "prepare"):
        work.agent.prepare(hired.worktree)

    status = hooks.run(here, "setup", hired.worktree, hired.environment())
    if status:
        kept = seat.run_folder(here) / "logs" / f"{hired.feature}-{hired.slice}-setup.log"
        kept.parent.mkdir(exist_ok=True)
        shutil.copyfile(hired.worktree / hooks.LOGS / "setup.log", kept)
        raise BraidError(f"the setup hook exited {status}; its output is in {kept}. Nothing of the worker is left: run the same command once it is fixed")


def _guard(worktree: Path) -> None:
    hooks = worktree / worker.RUN / "githooks"
    hooks.mkdir(exist_ok=True)
    (hooks / "pre-push").write_text(PRE_PUSH)
    (hooks / "pre-push").chmod(0o755)
    # Per worktree, so the person's own checkout keeps whatever hooks it had.
    git("config", "extensions.worktreeConfig", "true", cwd=worktree)
    git("config", "--worktree", "core.hooksPath", str(hooks), cwd=worktree)


def _command(hired: worker.Worker, work: seat.Seat, launcher: Launcher) -> list[str]:
    run = hired.worktree / worker.RUN
    parts = ["# Your assigned slice\n\n" + (run / "slice.md").read_text(encoding="utf-8"), seat.prompt(work, f"{worker.RUN}/slice.md")]
    if not work.agent.injects_contract:
        parts.insert(0, (run / "contract.md").read_text(encoding="utf-8"))
    text = SEPARATOR.join(part.strip() for part in parts) + "\n"
    return seat.command(work, hired.worktree, text, launcher.headless)


def _unwind(hired: worker.Worker, here: Path) -> None:
    # The teardown hook undoes what a setup that got halfway made outside the worktree; its own failure is not this one's.
    try:
        hooks.run(here, "teardown", hired.worktree, hired.environment())
    except BraidError:
        pass
    git("worktree", "remove", "--force", str(hired.worktree), cwd=here)
    git("branch", "-D", hired.branch, cwd=here)
