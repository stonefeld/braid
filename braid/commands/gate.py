from pathlib import Path

from braid import ui
from braid.domain import hooks, worker
from braid.errors import BraidError
from braid.run import git

summary = "run the repository's gate hook on the checkout you stand in"


def run(args: list[str]) -> None:
    if args:
        raise BraidError("usage: braid gate")
    here = Path(git("rev-parse", "--show-toplevel"))
    # In a worker's worktree the gate gets what its setup provisioned for it, such as its database.
    env = worker.load(here).environment() if (here / worker.RUN / "worker").is_file() else {"BRAID_WORKTREE": str(here)}
    hooks.check_gate(here, env)
    ui.result(f"the gate is green on {git('rev-parse', '--abbrev-ref', 'HEAD', cwd=here)}")
