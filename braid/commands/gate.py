from pathlib import Path

from braid import BraidError, ui
from braid.domain import hooks, worker
from braid.run import git

summary = "run the repository's gate hook on the checkout you stand in"


def run(args: list[str]) -> None:
    if args:
        raise BraidError("usage: braid gate")
    here = Path(git("rev-parse", "--show-toplevel"))
    # In a worker's worktree the gate gets what its setup provisioned for it, such as its database.
    env = worker.load(here).environment() if (here / worker.RUN / "worker").is_file() else {"BRAID_WORKTREE": str(here)}
    check(here, env)
    ui.result(f"the gate is green on {git('rev-parse', '--abbrev-ref', 'HEAD', cwd=here)}")


def check(checkout: Path, env: dict[str, str]) -> None:
    """Run the gate in `checkout`; red raises, naming its log."""
    hooks.gate(checkout)
    status = hooks.run(checkout, "gate", checkout, env)
    if status:
        raise BraidError(f"the gate exited {status}; its output is in {checkout / hooks.LOGS / 'gate.log'}")
