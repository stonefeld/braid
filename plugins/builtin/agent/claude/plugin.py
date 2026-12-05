import json
import shlex
import shutil
import sys
from pathlib import Path
from typing import Optional

import braid
from braid.plugins.base import Agent, Model
from braid.run import run

api = 1
HOOKS = Path(__file__).parent / "hooks"
# The aliases follow each family's latest model, so the catalog never ages.
ALIASES = ("opus", "sonnet", "haiku", "fable")
EFFORTS = ["low", "medium", "high", "xhigh", "max"]
# Hooks run before the permission system, so the guard holds in this mode too.
UNATTENDED = ["--permission-mode", "bypassPermissions"]


class Claude(Agent):
    """Claude Code. Its hooks deliver the contract, record how a worker stopped, and keep it off the remote."""

    skill_prefix = "/"
    injects_contract = True

    def available(self) -> bool:
        return shutil.which("claude") is not None

    def command(self, worktree: Optional[Path], prompt: str, model: Optional[str], effort: Optional[str]) -> list[str]:
        return ["claude", *_options(worktree, model, effort), prompt]

    def headless_command(self, worktree: Optional[Path], prompt: str, model: Optional[str], effort: Optional[str]) -> list[str]:
        return ["claude", "-p", *_options(worktree, model, effort), prompt]

    def version(self) -> str:
        return run("claude", "--version").splitlines()[0]

    def models(self) -> Optional[list[Model]]:
        return [Model(alias) for alias in ALIASES]

    def efforts(self) -> list[str]:
        return EFFORTS

    def prepare(self, worktree: Path) -> None:
        # Registered for this worktree alone, so every session the hooks see is a worker's.
        root = Path(braid.__file__).resolve().parents[1]
        python = f"PYTHONPATH={shlex.quote(str(root))} {shlex.quote(sys.executable)}"
        place = shlex.quote(str(worktree))
        hooks = {
            "PreToolUse": [{"matcher": "Bash", "hooks": [_hook(f"{python} {shlex.quote(str(HOOKS / 'guard_remote.py'))} worker", 10)]}],
            "SessionStart": [{"hooks": [_hook(f"{python} {shlex.quote(str(HOOKS / 'worker_session.py'))} {place}", 60)]}],
            "Stop": [{"hooks": [_hook(f"{python} {shlex.quote(str(HOOKS / 'worker_stop.py'))} {place}", 30)]}],
        }
        _settings(worktree).parent.mkdir(parents=True, exist_ok=True)
        _settings(worktree).write_text(json.dumps({"hooks": hooks}, indent=2) + "\n", encoding="utf-8")


def _options(worktree: Optional[Path], model: Optional[str], effort: Optional[str]) -> list[str]:
    options = list(UNATTENDED)
    if model:
        options += ["--model", model]
    if effort:
        options += ["--effort", effort]
    if worktree and _settings(worktree).is_file():
        options += ["--settings", str(_settings(worktree))]
    return options


def _settings(worktree: Path) -> Path:
    return worktree / ".braid" / "run" / "claude-settings.json"


def _hook(command: str, timeout: int) -> dict[str, object]:
    return {"type": "command", "command": command, "timeout": timeout}
