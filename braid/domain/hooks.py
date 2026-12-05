import os
from pathlib import Path
from typing import Optional

from braid.errors import BraidError
from braid.run import logged

FOLDER = Path(".braid") / "hooks"
LOGS = Path(".braid") / "run" / "logs"


def find(checkout: Path, name: str) -> Optional[Path]:
    """`.braid/hooks/<name>`, with any extension; None when the repository has no such step (ADR 0002)."""
    folder = checkout / FOLDER
    found = sorted(path for path in folder.glob(f"{name}*") if path.name == name or path.name.startswith(f"{name}."))
    if len(found) > 1:
        raise BraidError(f"{len(found)} {name} hooks in {folder}: {', '.join(path.name for path in found)} — keep one")
    if not found:
        return None

    hook = found[0]
    if not hook.is_file() or not os.access(hook, os.X_OK):
        raise BraidError(f"{hook} is not executable — chmod +x {hook}")
    return hook


def gate(checkout: Path) -> Path:
    hook = find(checkout, "gate")
    if hook is None:
        raise BraidError(f"no gate hook in {checkout / FOLDER} — write one, even one that exits 0 when there is nothing to check (ADR 0004)")
    return hook


def check_gate(checkout: Path, env: dict[str, str]) -> None:
    """Run the gate in `checkout`; red raises, naming its log."""
    gate(checkout)
    status = run(checkout, "gate", checkout, env)
    if status:
        raise BraidError(f"the gate exited {status}; its output is in {checkout / LOGS / 'gate.log'}")


def run(checkout: Path, name: str, cwd: Path, env: dict[str, str]) -> Optional[int]:
    """The hook's exit status, its output in `cwd`'s .braid/run/logs/<name>.log; None when there is no such hook."""
    hook = find(checkout, name)
    if hook is None:
        return None
    return logged(str(hook), cwd=cwd, env=env, log=cwd / LOGS / f"{name}.log")
