import json
import os
import shlex
import shutil
import sys
import time
from pathlib import Path
from typing import Optional

from braid.domain.repo import primary_checkout
from braid.errors import BraidError
from braid.plugins.base import Launcher
from braid.run import run

api = 1
# orca's scan picks a new worktree up a few seconds after `git worktree add`; until then every selector for it fails.
SCAN_SECONDS = 30


class Plugin(Launcher):
    # `orca worktree rm --force` removes the directory, not just the card.
    owns_worktree = True

    def available(self) -> bool:
        """Installed is not usable: the app can be closed. Never starts it."""
        cli = _cli()
        if cli is None:
            return False
        try:
            status = json.loads(run(cli, "status", "--json"))
            return bool(status.get("ok") and status.get("result", {}).get("runtime", {}).get("reachable"))
        except (BraidError, ValueError, AttributeError):
            return False

    def launch(self, worktree: Path, title: str, command: list[str]) -> None:
        cli = _cli()
        if cli is None:
            raise BraidError("cannot find the orca CLI — set ORCA_CLI_COMMAND to it")

        selector = f"path:{worktree}"
        for _ in range(SCAN_SECONDS):
            try:
                run(cli, "worktree", "show", "--worktree", selector, "--json")
                break
            except BraidError:
                time.sleep(1)
        else:
            # orca scans the worktrees of the repositories added to it, and only those.
            checkout = primary_checkout(worktree) or worktree
            raise BraidError(f"orca has not seen {worktree} — is its repository added to orca? orca repo add --path {checkout}")

        # Nests the worker's card under the orchestrator's worktree, which orca resolves from our cwd; a card orca will not change still gets its terminal.
        try:
            run(
                cli,
                "worktree",
                "set",
                "--worktree",
                selector,
                "--parent-worktree",
                "current",
                "--display-name",
                title,
                "--workspace-status",
                "in-progress",
                "--json",
            )
        except BraidError:
            pass
        run(cli, "terminal", "create", "--worktree", selector, "--title", title, "--command", shlex.join(command), "--json")

    def forget(self, worktree: Path) -> None:
        cli = _cli()
        if cli is None or not self.available():
            return
        try:
            run(cli, "worktree", "rm", "--worktree", f"path:{worktree}", "--force", "--json")
        except BraidError:
            pass

    def send(self, worktree: Path, text: str) -> None:
        cli = _cli()
        if cli is None:
            raise BraidError("cannot find the orca CLI — set ORCA_CLI_COMMAND to it")
        listed = run(cli, "terminal", "list", "--worktree", f"path:{worktree}", "--json")
        try:
            handle = str(json.loads(listed)["result"]["terminals"][0]["handle"])
        except (ValueError, KeyError, IndexError, TypeError):
            raise BraidError(f"no orca terminal in {worktree}") from None
        run(cli, "terminal", "send", "--terminal", handle, "--text", text, "--enter", "--json")


def _cli() -> Optional[str]:
    """The orca CLI to call. On Linux outside orca's own terminals, bare `orca` is the GNOME screen reader: calling it starts speech."""
    if os.environ.get("ORCA_CLI_COMMAND"):
        return os.environ["ORCA_CLI_COMMAND"]
    if os.environ.get("ORCA_DEV_REPO_ROOT"):
        return "orca-dev"
    if sys.platform.startswith("linux") and not os.environ.get("ORCA_TERMINAL_HANDLE"):
        return "orca-ide" if shutil.which("orca-ide") else None
    return "orca" if shutil.which("orca") else None
