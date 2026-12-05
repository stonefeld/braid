import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parents[2]
BRAID = str(ROOT / "bin" / "braid")

# An agent that records its prompt and how it was started, then exits as a worker that did nothing would.
STUB = """
import sys
from pathlib import Path
from typing import Optional
from braid.plugins.base import Agent

api = 1
SCRIPT = "import sys; from pathlib import Path; Path('.braid/run/seen').write_text(chr(0).join(sys.argv[1:]))"


class Stub(Agent):
    def available(self) -> bool:
        return True

    def command(self, worktree: Optional[Path], prompt: str, model: Optional[str], effort: Optional[str]) -> list[str]:
        return [sys.executable, "-c", SCRIPT, prompt, str(model), str(effort), "interactive"]

    def headless_command(self, worktree: Optional[Path], prompt: str, model: Optional[str], effort: Optional[str]) -> list[str]:
        return [sys.executable, "-c", SCRIPT, prompt, str(model), str(effort), "headless"]

    def efforts(self) -> list[str]:
        return ["high"]
"""
SLICE = "# {id}\n\n```braid\ncomplexity: {complexity}\nsetup: {setup}\nblocked-by:\n```\n\n## What to build\n\n{what}\n"
# Writes the environment it was given where the test can read it, and says something for the log.


def git(*args: str, cwd: Path) -> str:
    done = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, check=True, capture_output=True, text=True)
    return done.stdout.strip()


class Repository(unittest.TestCase):
    """A repository with nothing in it but braid's configuration and one feature, on the feature's branch."""

    def setUp(self) -> None:
        base = Path(tempfile.mkdtemp()).resolve()
        self.home, self.repo = base / "home", base / "project"
        self.home.mkdir()
        self.repo.mkdir()
        git("init", "-q", "-b", "main", cwd=self.repo)
        (self.repo / "app.txt").write_text("one\ntwo\nthree\n")
        self.write(".braid/config.ini", "schema = 1\nsource = files\nreview = none\naudit = none\n[source]\nfolder = docs/specs\n")
        self.slice("01-login", what="Add the login.")
        git("add", "-A", cwd=self.repo)
        git("commit", "-q", "-m", "initial", cwd=self.repo)
        git("checkout", "-q", "-b", "feat/auth", cwd=self.repo)

        stub = self.home / ".config/braid/plugins/agent/stub/plugin.py"
        stub.parent.mkdir(parents=True)
        stub.write_text(STUB)
        config = "agent = stub\nlauncher = detached\nmax_workers = 4\n[work]\nmodel = zebra\neffort = high\nskill = tdd\n[high]\nmodel = yak\n"
        (self.home / ".config/braid/config.ini").write_text(config)

    def write(self, name: str, text: str, where: Optional[Path] = None) -> Path:
        path = (where or self.repo) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def slice(self, slice_id: str, complexity: str = "low", setup: str = "no", what: str = "Do nothing.", where: Optional[Path] = None) -> None:
        text = SLICE.format(id=slice_id, complexity=complexity, setup=setup, what=what)
        self.write(f"docs/specs/auth/{slice_id}.md", text, where)

    def braid(self, *args: str, cwd: Optional[Path] = None) -> subprocess.CompletedProcess[str]:
        env = {**os.environ, "HOME": str(self.home)}
        return subprocess.run([BRAID, *args], cwd=cwd or self.repo, capture_output=True, text=True, env=env)

    def spawn(self, slice_id: str = "01-login", cwd: Optional[Path] = None) -> Path:
        done = self.braid("spawn", "auth", slice_id, cwd=cwd)
        self.assertEqual(done.returncode, 0, done.stderr)
        return self.worktree(slice_id)

    def worktree(self, slice_id: str) -> Path:
        return self.home / ".braid/worktrees/project/auth" / slice_id

    def stopped(self, worktree: Path) -> str:
        """The status the worker's finish wrote once its agent exited."""
        status = worktree / ".braid/run/status"
        for _ in range(200):
            if status.is_file() and "at=" in status.read_text():
                return status.read_text()
            time.sleep(0.05)
        self.fail(f"no status in {worktree}; its session said: {self.session(worktree)}")

    def session(self, worktree: Path) -> str:
        log = worktree / ".braid/run/session.log"
        return log.read_text() if log.is_file() else ""
