import os
import re
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from typing import Optional

from braid.domain import hooks, worker
from braid.errors import BraidError
from braid.plugins.base import Agent, Turn

ROOT = Path(__file__).resolve().parents[1]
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

    def command(self, worktree: Path, prompt: str, model: Optional[str], effort: Optional[str]) -> list[str]:
        return [sys.executable, "-c", SCRIPT, prompt, str(model), str(effort), "interactive"]

    def headless_command(self, worktree: Path, prompt: str, model: Optional[str], effort: Optional[str]) -> list[str]:
        return [sys.executable, "-c", SCRIPT, prompt, str(model), str(effort), "headless"]

    def efforts(self) -> list[str]:
        return ["high"]
"""
SLICE = "# {id}\n\n```braid\ncomplexity: {complexity}\nsetup: {setup}\nblocked-by:\n```\n\n## What to build\n\n{what}\n"
HOOK_ENVIRONMENT = ("BRAID_WORKTREE", "BRAID_FEATURE", "BRAID_SLICE", "BRAID_BASE", "BRAID_BASE_SHA", "BRAID_WORKER_KEY", "BRAID_NEEDS_SETUP")
# Writes the environment it was given where the test can read it, and says something for the log.
SETUP = "#!/bin/sh\nenv | grep '^BRAID_' > \"$BRAID_WORKTREE/.braid/run/setup-env\"\necho provisioned\n"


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
        self.write(".braid/config.ini", "schema = 1\nsource = files\nreview = none\naudit = none\n")
        self.slice("01-login", what="Add the login.")
        git("add", "-A", cwd=self.repo)
        git("commit", "-q", "-m", "initial", cwd=self.repo)
        git("checkout", "-q", "-b", "feat/auth", cwd=self.repo)

        stub = self.home / ".config/braid/plugins/agent/stub/__init__.py"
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
        self.write(f"roadmap/auth/{slice_id}.md", text, where)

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


class Spawn(Repository):
    # e2e.sh: "a repository with nothing in it" — no hooks, no .gitignore, no tracker.
    def test_a_repository_with_nothing_in_it_gets_a_worker(self) -> None:
        worktree = self.spawn()
        self.assertIn("state=done-no-report", self.stopped(worktree))
        self.assertEqual(git("rev-parse", "--abbrev-ref", "HEAD", cwd=worktree), "worker/auth/01-login")
        self.assertEqual(git("rev-parse", "HEAD", cwd=worktree), git("rev-parse", "feat/auth", cwd=self.repo))
        self.assertFalse((worktree / ".braid/run/logs/setup.log").exists())
        self.assertEqual(git("status", "--porcelain", cwd=self.repo), "")
        self.assertEqual(git("status", "--porcelain", cwd=worktree), "")

    def test_the_agent_runs_the_work_seat_on_its_slice(self) -> None:
        worktree = self.spawn()
        self.stopped(worktree)
        prompt, model, effort, mode = (worktree / ".braid/run/seen").read_text().split("\x00")
        self.assertEqual((model, effort, mode), ("zebra", "high", "headless"))
        self.assertIn("# Worker contract", prompt)
        self.assertLess(prompt.index("# Worker contract"), prompt.index("Add the login."))
        self.assertIn("Use the skill 'tdd'. .braid/run/slice.md", prompt)
        self.assertIn(".braid/run/report.md", prompt)
        self.assertIn(".braid/run/finish", prompt)
        self.assertEqual((worktree / ".braid/run/slice.md").read_text(), (self.repo / "roadmap/auth/01-login.md").read_text())
        self.assertIn("# Worker contract", (worktree / ".braid/run/contract.md").read_text())

    def test_a_slices_complexity_outranks_its_seat(self) -> None:
        self.slice("02-session", complexity="high")
        worktree = self.spawn("02-session")
        self.stopped(worktree)
        self.assertEqual((worktree / ".braid/run/seen").read_text().split("\x00")[1:3], ["yak", "high"])
        recorded = (worktree / ".braid/run/worker").read_text()
        self.assertIn("model=yak\n", recorded)
        self.assertIn("effort=high\n", recorded)

    # e2e.sh: "the remote, for an agent that cannot be hooked" — git refuses it, whatever the agent.
    def test_a_worker_cannot_push_and_the_checkout_keeps_its_own_hooks(self) -> None:
        remote = self.repo.parent / "remote.git"
        git("init", "-q", "--bare", str(remote), cwd=self.repo)
        git("remote", "add", "origin", str(remote), cwd=self.repo)
        worktree = self.spawn()

        pushed = subprocess.run(["git", "push", "origin", "HEAD"], cwd=worktree, capture_output=True, text=True)
        self.assertNotEqual(pushed.returncode, 0)
        self.assertIn("Workers do not push", pushed.stderr)
        self.assertEqual(git("ls-remote", str(remote), cwd=self.repo), "")
        self.assertEqual(git("status", "--porcelain", cwd=worktree), "")
        self.assertEqual(subprocess.run(["git", "config", "core.hooksPath"], cwd=self.repo, capture_output=True).returncode, 1)
        self.assertEqual(subprocess.run(["git", "push", "-q", "origin", "feat/auth"], cwd=self.repo).returncode, 0)

    def test_the_same_slice_twice_is_refused(self) -> None:
        self.spawn()
        done = self.braid("spawn", "auth", "01-login")
        self.assertEqual(done.returncode, 1)
        self.assertIn("already exists", done.stderr)

    def test_a_worker_is_not_spawned_from_a_worker(self) -> None:
        worktree = self.spawn()
        done = self.braid("spawn", "auth", "01-login", cwd=worktree)
        self.assertEqual(done.returncode, 1)
        self.assertIn("a worker's worktree", done.stderr)

    def test_a_detached_head_has_no_feature_branch_to_cut_from(self) -> None:
        git("checkout", "-q", "--detach", cwd=self.repo)
        done = self.braid("spawn", "auth", "01-login")
        self.assertEqual(done.returncode, 1)
        self.assertIn("HEAD is detached", done.stderr)

    # e2e.sh: "where the guidance used to stop" — a feature with nothing in it says which seat fills it.
    def test_a_feature_without_slices_points_at_the_design_seat(self) -> None:
        (self.repo / "roadmap/empty").mkdir(parents=True)
        done = self.braid("spawn", "empty", "01")
        self.assertEqual(done.returncode, 1)
        self.assertIn("braid design empty", done.stderr)

    def test_a_slice_the_feature_does_not_have_lists_the_ones_it_has(self) -> None:
        done = self.braid("spawn", "auth", "07-nope")
        self.assertEqual(done.returncode, 1)
        self.assertIn("no slice '07-nope' in feature 'auth' — it has 01-login", done.stderr)
        self.assertFalse(self.worktree("07-nope").exists())


class Hooks(Repository):
    def hook(self, name: str, text: str = SETUP, mode: int = 0o755) -> Path:
        path = self.write(f".braid/hooks/{name}", text)
        path.chmod(mode)
        return path

    def test_setup_runs_in_the_worktree_with_the_documented_environment(self) -> None:
        self.hook("setup.sh")
        worktree = self.spawn()
        env = dict(line.split("=", 1) for line in (worktree / ".braid/run/setup-env").read_text().splitlines())
        # compat.sh: "what crosses into another process", spelled out rather than derived.
        self.assertEqual(set(env) - set(os.environ), set(HOOK_ENVIRONMENT))
        self.assertEqual(env["BRAID_WORKTREE"], str(worktree))
        self.assertEqual((env["BRAID_FEATURE"], env["BRAID_SLICE"], env["BRAID_BASE"]), ("auth", "01-login", "feat/auth"))
        self.assertEqual(env["BRAID_BASE_SHA"], git("rev-parse", "feat/auth", cwd=self.repo))
        self.assertEqual(env["BRAID_NEEDS_SETUP"], "no")
        self.assertRegex(env["BRAID_WORKER_KEY"], r"^[a-z][a-z0-9_]{0,40}$")
        self.assertEqual((worktree / ".braid/run/logs/setup.log").read_text(), "provisioned\n")
        self.assertEqual(git("status", "--porcelain", cwd=worktree), "")

    def test_a_slice_that_needs_setup_says_so(self) -> None:
        self.hook("setup")
        self.slice("02-schema", setup="yes")
        env = (self.spawn("02-schema") / ".braid/run/setup-env").read_text()
        self.assertIn("BRAID_NEEDS_SETUP=yes", env)

    def test_no_two_workers_share_a_key(self) -> None:
        keys = {worker.key(self.repo, feature, slice_id) for feature in ("auth", "billing") for slice_id in ("01", "01-login", "01_login")}
        self.assertEqual(len(keys), 6)
        self.assertTrue(all(re.fullmatch(r"[a-z][a-z0-9_]*", k) and len(k) <= 40 for k in keys))
        self.assertNotEqual(worker.key(self.repo, "auth", "01"), worker.key(self.repo.parent / "clone", "auth", "01"))

    def test_a_failing_setup_leaves_nothing_behind_but_its_log(self) -> None:
        self.hook("setup", "#!/bin/sh\necho no database here\nexit 3\n")
        done = self.braid("spawn", "auth", "01-login")
        self.assertEqual(done.returncode, 1)
        self.assertIn("setup hook exited 3", done.stderr)
        self.assertFalse(self.worktree("01-login").exists())
        self.assertEqual(git("branch", "--list", "worker/*", cwd=self.repo), "")
        log = re.search(r"in (\S+setup\.log)", done.stderr)
        assert log
        self.assertEqual(Path(log[1]).read_text(), "no database here\n")

    def test_a_failing_setup_is_torn_down(self) -> None:
        self.hook("setup", "#!/bin/sh\nexit 1\n")
        self.hook("teardown", f'#!/bin/sh\necho "$BRAID_SLICE" > {self.repo.parent}/torn\n')
        self.braid("spawn", "auth", "01-login")
        self.assertEqual((self.repo.parent / "torn").read_text(), "01-login\n")

    def test_two_hooks_with_one_name_is_an_error_with_the_fix(self) -> None:
        self.hook("setup.sh")
        self.hook("setup.py")
        with self.assertRaisesRegex(BraidError, r"2 setup hooks in .*: setup\.py, setup\.sh — keep one"):
            hooks.find(self.repo, "setup")
        done = self.braid("spawn", "auth", "01-login")
        self.assertEqual(done.returncode, 1)
        self.assertFalse(self.worktree("01-login").exists())

    def test_a_hook_that_cannot_run_is_an_error_with_the_fix(self) -> None:
        path = self.hook("gate", mode=0o644)
        with self.assertRaisesRegex(BraidError, f"{path} is not executable — chmod \\+x {path}"):
            hooks.find(self.repo, "gate")

    def test_a_missing_hook_is_a_step_that_does_not_exist(self) -> None:
        self.hook("teardown-feature")
        self.assertIsNone(hooks.find(self.repo, "teardown"))
        self.assertIsNone(hooks.run(self.repo, "teardown", self.repo, {}))
        self.assertEqual(hooks.find(self.repo, "teardown-feature"), self.repo / ".braid/hooks/teardown-feature")

    # e2e.sh: "the branch you stand on is where the instructions live".
    def test_the_feature_worktree_you_stand_on_is_where_hooks_and_slices_come_from(self) -> None:
        git("checkout", "-q", "main", cwd=self.repo)
        seat = self.repo.parent / "feat-beta"
        git("worktree", "add", "-q", "-b", "feat/beta", str(seat), cwd=self.repo)
        self.write(".braid/hooks/setup", SETUP, seat).chmod(0o755)
        self.slice("05-beta", what="Only on beta.", where=seat)
        git("add", "-A", cwd=seat)
        git("commit", "-q", "-m", "beta brings its own hook and slice", cwd=seat)

        worktree = self.spawn("05-beta", cwd=seat)
        self.assertIn("BRAID_BASE=feat/beta", (worktree / ".braid/run/setup-env").read_text())
        self.assertIn("Only on beta.", (worktree / ".braid/run/slice.md").read_text())
        self.assertFalse((self.repo / ".braid/hooks").exists())


class Protocol(Repository):
    """What a worker leaves in .braid/run/, and the state braid reads off it and git."""

    def made(self) -> worker.Worker:
        worktree = self.spawn()
        self.stopped(worktree)
        (worktree / ".braid/run/status").unlink()
        return worker.load(worktree)

    def work(self, w: worker.Worker, report: bool = True) -> None:
        (w.worktree / "login.txt").write_text("login\n")
        git("add", "-A", cwd=w.worktree)
        git("commit", "-q", "-m", "feat: login", cwd=w.worktree)
        if report:
            (w.worktree / ".braid/run/report.md").write_text("Added the login.\n")

    def finish(self, w: worker.Worker) -> str:
        done = subprocess.run([str(w.worktree / ".braid/run/finish")], capture_output=True, text=True, env={**os.environ, "HOME": str(self.home)})
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def aged(self, w: worker.Worker) -> None:
        old = time.time() - worker.STALE_AFTER - 60
        for path in [w.worktree / ".braid/run", *(w.worktree / ".braid/run").rglob("*"), w.worktree / ".git"]:
            os.utime(path, (old, old))
        index = Path(git("rev-parse", "--git-dir", cwd=w.worktree)) / "index"
        os.utime(index, (old, old))

    def test_the_worker_is_recorded_where_it_runs(self) -> None:
        w = self.made()
        self.assertEqual(
            (w.feature, w.slice, w.branch, w.base, w.agent, w.launcher), ("auth", "01-login", "worker/auth/01-login", "feat/auth", "stub", "detached")
        )
        self.assertEqual((w.model, w.effort, w.needs_setup), ("zebra", "high", "no"))

    # e2e.sh: "workers finish".
    def test_a_worker_that_committed_and_reported_is_done(self) -> None:
        w = self.made()
        self.work(w)
        self.assertEqual(self.finish(w), "done")
        self.assertEqual(worker.state(w, None), "done")
        status = (w.worktree / ".braid/run/status").read_text()
        self.assertRegex(status, r"^state=done\nbranch=worker/auth/01-login\nhead=[0-9a-f]+\nat=\d+\n$")

    def test_silence_is_not_success(self) -> None:
        w = self.made()
        self.work(w, report=False)
        self.finish(w)
        self.assertEqual(worker.state(w, None), "done-no-report")

    def test_a_dirty_tree_outranks_a_report(self) -> None:
        w = self.made()
        self.work(w)
        (w.worktree / "scratch.txt").write_text("scratch\n")
        self.finish(w)
        self.assertEqual(worker.state(w, None), "dirty")
        (w.worktree / "scratch.txt").unlink()
        self.finish(w)
        self.assertEqual(worker.state(w, None), "done")

    def test_a_question_puts_the_worker_in_asking(self) -> None:
        w = self.made()
        (w.worktree / ".braid/run/ask.md").write_text("Which database?\n")
        self.assertEqual(worker.state(w, None), "asking")
        self.finish(w)
        self.assertEqual(worker.state(w, None), "asking")

    def test_no_status_is_working_until_nothing_moves(self) -> None:
        w = self.made()
        self.assertEqual(worker.state(w, None), "working")
        self.aged(w)
        self.assertEqual(worker.state(w, None), "stale")
        self.assertEqual(worker.state(w, Turns(Turn(time.time(), "running", time.time()))), "working")

    def test_the_agents_own_turns_outrank_an_older_status(self) -> None:
        w = self.made()
        self.work(w, report=False)
        self.finish(w)
        later = time.time() + 5
        self.assertEqual(worker.state(w, Turns(Turn(later, "running", later))), "working")
        (w.worktree / ".braid/run/report.md").write_text("Fixed what was asked.\n")
        self.assertEqual(worker.state(w, Turns(Turn(later, "ended", later))), "done")
        self.assertEqual(worker.state(w, Turns(Turn(0, "running", 0))), "done-no-report")

    # e2e.sh: "what a worker's own run leaves behind".
    def test_nothing_a_worker_runs_leaves_in_its_run_folder_can_be_committed(self) -> None:
        w = self.made()
        (w.worktree / ".braid/run/logs").mkdir(exist_ok=True)
        (w.worktree / ".braid/run/logs/test.log").write_text("a long test run\n")
        (w.worktree / "real.txt").write_text("real\n")
        git("add", "-A", cwd=w.worktree)
        self.assertEqual(git("status", "--porcelain", cwd=w.worktree), "A  real.txt")
        # Nothing of the project's or the person's git configuration was changed to make that true.
        self.assertFalse((self.repo / ".gitignore").exists())
        self.assertEqual(subprocess.run(["git", "config", "core.excludesFile"], cwd=w.worktree, capture_output=True).returncode, 1)

    # e2e.sh: "braid's scratch space, forced into a branch".
    def test_a_run_folder_forced_into_the_branch_is_named(self) -> None:
        w = self.made()
        self.work(w)
        self.assertEqual(worker.leaked(w), [])
        git("add", "-f", ".braid/run/report.md", cwd=w.worktree)
        git("commit", "-q", "-m", "leak", cwd=w.worktree)
        self.assertEqual(worker.leaked(w), [".braid/run/report.md"])


class Turns(Agent):
    def __init__(self, latest: Turn) -> None:
        self.latest = latest

    def available(self) -> bool:
        return True

    def command(self, worktree: Path, prompt: str, model: Optional[str], effort: Optional[str]) -> list[str]:
        return []

    def turn(self, worktree: Path, since: float) -> Optional[Turn]:
        return self.latest


if __name__ == "__main__":
    unittest.main()
