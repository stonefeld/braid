import os
import re
import subprocess
import time
import unittest
from pathlib import Path

from braid.domain import worker
from braid.plugins.base import Source, supports
from braid.plugins.loader import plugin
from test.scenarios.fixture import STUB, Repository, git

GATE = "#!/bin/sh\n! grep -q BROKEN app.txt\n"
# The stub agent of test_workers, which also says which sessions it was asked to archive.
ARCHIVING = STUB + (
    "\n    def archive(self, worktree: Path, since: float) -> None:\n        (Path.home() / 'archived').open('a').write(f'{worktree} {since > 0}\\n')\n"
)
# A launcher that removes the worktree itself on forget, the way orca does: with git, which also deregisters it.
GREEDY = """
import subprocess
from pathlib import Path
from braid.plugins.base import Launcher

api = 1


class Greedy(Launcher):
    headless = True
    owns_worktree = True

    def available(self) -> bool:
        return True

    def launch(self, worktree: Path, title: str, command: list[str]) -> None:
        subprocess.run(command, cwd=worktree, capture_output=True)

    def forget(self, worktree: Path) -> None:
        subprocess.run(["git", "worktree", "remove", "--force", str(worktree)], cwd=worktree, capture_output=True)
"""


class Landing(Repository):
    """A feature with a gate, and workers on it that a test finishes by committing, the way a worker does."""

    def setUp(self) -> None:
        super().setUp()
        git("config", "user.name", "t", cwd=self.repo)
        git("config", "user.email", "t@t", cwd=self.repo)
        self.write(".braid/hooks/gate", GATE).chmod(0o755)
        for slice_id in ("02-session", "03-audit", "05-bad", "06-leaky", "07-greedy", "09-fresh"):
            self.slice(slice_id)
        git("add", "-A", cwd=self.repo)
        git("commit", "-q", "-m", "chore: a gate, and the slices", cwd=self.repo)
        self.write(".config/braid/plugins/agent/stub/plugin.py", ARCHIVING, self.home)

    def ready(self, slice_id: str) -> Path:
        worktree = self.spawn(slice_id)
        self.stopped(worktree)
        return worktree

    def work(self, slice_id: str, file: str, content: str, report: bool = True) -> Path:
        worktree = self.ready(slice_id)
        self.commit(worktree, file, content, slice_id)
        if report:
            (worktree / ".braid/run/report.md").write_text(f"Did {slice_id}.\n")
        self.finish(worktree)
        return worktree

    def commit(self, worktree: Path, file: str, content: str, message: str) -> None:
        (worktree / file).write_text(content)
        git("add", "-A", cwd=worktree)
        git("commit", "-q", "-m", message, cwd=worktree)

    def finish(self, worktree: Path) -> None:
        env = {**os.environ, "HOME": str(self.home)}
        subprocess.run([str(worktree / ".braid/run/finish")], capture_output=True, check=True, env=env)

    def working(self, worktree: Path) -> None:
        """No status yet, and the run folder just moved: an agent mid-turn."""
        (worktree / ".braid/run/status").unlink()

    def aged(self, worktree: Path) -> None:
        old = time.time() - worker.STALE_AFTER - 60
        for path in [worktree / ".braid/run", *(worktree / ".braid/run").rglob("*")]:
            os.utime(path, (old, old))
        index = Path(git("rev-parse", "--git-dir", cwd=worktree)) / "index"
        os.utime(index, (old, old))

    def head(self, ref: str = "feat/auth") -> str:
        return git("rev-parse", ref, cwd=self.repo)

    def has(self, ref: str) -> bool:
        return git("for-each-ref", ref, cwd=self.repo) != ""

    def landed(self, slice_id: str) -> bool:
        return self.has(f"refs/braid/landed/auth/{slice_id}")


class Gate(Landing):
    # e2e.sh: "the gate".
    def test_a_clean_worker_passes_the_gate(self) -> None:
        worktree = self.work("01-login", "login.txt", "login\n")
        done = self.braid("gate", cwd=worktree)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.braid("gate").returncode, 0)

    def test_a_red_gate_fails_and_says_where_its_output_is(self) -> None:
        self.write("app.txt", "BROKEN\n")
        done = self.braid("gate")
        self.assertEqual(done.returncode, 1)
        self.assertIn("the gate exited 1", done.stderr)
        self.assertTrue((self.repo / ".braid/run/logs/gate.log").is_file())

    def test_no_gate_is_refused_even_though_nothing_was_checked(self) -> None:
        (self.repo / ".braid/hooks/gate").unlink()
        done = self.braid("gate")
        self.assertEqual(done.returncode, 1)
        self.assertIn("even one that exits 0", done.stderr)

    def test_a_gate_in_a_worker_runs_with_the_workers_environment(self) -> None:
        self.write(".braid/hooks/gate", '#!/bin/sh\necho "$BRAID_WORKER_KEY" > key\n').chmod(0o755)
        git("commit", "-q", "-am", "chore: a gate that says whose it is", cwd=self.repo)
        worktree = self.ready("01-login")
        self.assertEqual(self.braid("gate", cwd=worktree).returncode, 0)
        self.assertEqual((worktree / "key").read_text().strip(), worker.load(worktree).key)

    # e2e.sh: "the branch you stand on is where the instructions live" — a feature may bring its own gate.
    def test_the_gate_is_the_one_of_the_branch_you_stand_on(self) -> None:
        git("checkout", "-q", "main", cwd=self.repo)
        seat = self.repo.parent / "feat-beta"
        git("worktree", "add", "-q", "-b", "feat/beta", str(seat), cwd=self.repo)
        self.write(".braid/hooks/gate", "#!/bin/sh\ntest -f beta-marker\n", seat).chmod(0o755)
        git("add", "-A", cwd=seat)
        git("commit", "-q", "-m", "beta brings its own gate", cwd=seat)

        self.assertEqual(self.braid("gate", cwd=seat).returncode, 1)
        (seat / "beta-marker").write_text("")
        self.assertEqual(self.braid("gate", cwd=seat).returncode, 0)
        self.assertFalse((self.repo / ".braid/hooks/gate").exists())


class Land(Landing):
    # e2e.sh: "integrating".
    def test_workers_land_one_after_another_and_a_conflict_stops_in_place(self) -> None:
        self.work("01-login", "login.txt", "login\n")
        self.work("02-session", "app.txt", "one\nSESSION\nthree\n")
        audit = self.work("03-audit", "app.txt", "one\nAUDIT\nthree\n")
        self.assertEqual(self.braid("land", "01-login").returncode, 0)
        self.assertEqual(self.braid("land", "02-session").returncode, 0)

        done = self.braid("land", "03-audit")
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn("braid land --continue 03-audit", done.stdout)
        self.assertTrue(Path(git("rev-parse", "--path-format=absolute", "--git-path", "rebase-merge", cwd=audit)).is_dir())
        done = self.braid("land", "--continue", "03-audit")
        self.assertEqual(done.returncode, 1)
        self.assertIn("app.txt", done.stderr)

        (audit / "app.txt").write_text("one\nSESSION+AUDIT\nthree\n")
        git("add", "app.txt", cwd=audit)
        done = self.braid("land", "--continue", "03-audit")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(git("log", "--merges", "--oneline", "feat/auth", cwd=self.repo), "")
        self.assertEqual(git("log", "--format=%s", "-3", "feat/auth", cwd=self.repo).split("\n"), ["03-audit", "02-session", "01-login"])
        self.assertEqual((self.repo / "app.txt").read_text(), "one\nSESSION+AUDIT\nthree\n")
        self.assertTrue(all(self.landed(s) for s in ("01-login", "02-session", "03-audit")))

    def test_abort_puts_the_worker_back(self) -> None:
        self.work("02-session", "app.txt", "one\nSESSION\nthree\n")
        audit = self.work("03-audit", "app.txt", "one\nAUDIT\nthree\n")
        before = git("rev-parse", "HEAD", cwd=audit)
        self.braid("land", "02-session")
        self.assertEqual(self.braid("land", "03-audit").returncode, 2)
        self.assertEqual(self.braid("land", "--abort", "03-audit").returncode, 0)
        self.assertEqual(git("rev-parse", "HEAD", cwd=audit), before)
        self.assertFalse(self.landed("03-audit"))

    # Old bug: the landed marker had no feature in it, so a later feature's slice 01 read as done.
    def test_the_landed_marker_is_filed_under_its_feature(self) -> None:
        self.work("01-login", "login.txt", "login\n")
        self.braid("land", "01-login")
        self.assertEqual(git("for-each-ref", "--format=%(refname)", "refs/braid/", cwd=self.repo), "refs/braid/landed/auth/01-login")
        self.assertEqual(git("rev-parse", "refs/braid/landed/auth/01-login", cwd=self.repo), self.head())

    # Old bug: a stale worker in a long build could be landed.
    def test_a_worker_not_stopped_is_not_landed(self) -> None:
        worktree = self.work("01-login", "login.txt", "login\n")
        self.working(worktree)
        done = self.braid("land", "01-login")
        self.assertEqual(done.returncode, 1)
        self.assertIn("working", done.stderr)
        self.assertIn("braid wait", done.stderr)
        self.aged(worktree)
        done = self.braid("land", "01-login")
        self.assertEqual(done.returncode, 1)
        self.assertIn("stale", done.stderr)
        self.assertFalse(self.landed("01-login"))

    def test_uncommitted_work_is_not_landed(self) -> None:
        worktree = self.work("01-login", "login.txt", "login\n")
        (worktree / "scratch.txt").write_text("scratch\n")
        done = self.braid("land", "01-login")
        self.assertEqual(done.returncode, 1)
        self.assertIn("scratch.txt", done.stderr)

    def test_a_worker_with_nothing_on_it_has_nothing_to_land(self) -> None:
        self.ready("09-fresh")
        done = self.braid("land", "09-fresh")
        self.assertEqual(done.returncode, 1)
        self.assertIn("nothing to land", done.stderr)

    # Old bug: land rebased onto the branch you stood on.
    def test_a_worker_lands_on_its_own_base_and_only_when_told_to_from_elsewhere(self) -> None:
        self.work("01-login", "login.txt", "login\n")
        trunk = self.repo.parent / "trunk"
        git("worktree", "add", "-q", str(trunk), "main", cwd=self.repo)
        main = self.head("main")

        done = self.braid("land", "01-login", cwd=trunk)
        self.assertEqual(done.returncode, 1)
        self.assertIn("--force", done.stderr)
        self.assertFalse(self.landed("01-login"))

        done = self.braid("land", "--force", "01-login", cwd=trunk)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.head("main"), main)
        self.assertEqual(git("log", "--format=%s", "-1", "feat/auth", cwd=self.repo), "01-login")
        self.assertTrue((self.repo / "login.txt").is_file())

    def test_a_required_review_must_say_land(self) -> None:
        self.write(".braid/config.ini", "schema = 1\nsource = files\nreview = required\naudit = none\n[source]\nfolder = docs/specs\n")
        worktree = self.work("01-login", "login.txt", "login\n")
        done = self.braid("land", "01-login")
        self.assertEqual(done.returncode, 1)
        self.assertIn("review.md", done.stderr)
        (worktree / ".braid/run/review.md").write_text("verdict: fix\nlogin.txt: say why\n")
        done = self.braid("land", "01-login")
        self.assertEqual(done.returncode, 1)
        self.assertIn("verdict: fix", done.stderr)
        (worktree / ".braid/run/review.md").write_text("verdict: land\n")
        self.assertEqual(self.braid("land", "01-login").returncode, 0)

    def test_without_a_gate_nothing_lands(self) -> None:
        self.work("01-login", "login.txt", "login\n")
        git("rm", "-q", ".braid/hooks/gate", cwd=self.repo)
        git("commit", "-q", "-m", "no gate", cwd=self.repo)
        before = self.head()
        done = self.braid("land", "01-login")
        self.assertEqual(done.returncode, 1)
        self.assertIn("ADR 0004", done.stderr)
        self.assertEqual(self.head(), before)

    # e2e.sh: "braid's scratch space, forced into a branch".
    def test_braids_scratch_space_in_the_branch_is_not_landed(self) -> None:
        worktree = self.work("06-leaky", "leak.txt", "leak\n")
        git("add", "-f", ".braid/run/report.md", cwd=worktree)
        git("commit", "-q", "-m", "leak", cwd=worktree)
        self.finish(worktree)
        done = self.braid("land", "06-leaky")
        self.assertEqual(done.returncode, 1)
        self.assertIn(".braid/run/report.md", done.stderr)
        self.assertEqual(git("ls-files", "--", ".braid/run", cwd=self.repo), "")

    # e2e.sh: "a gate that goes red". Old bug: the hint undid one commit, whatever the landing brought.
    def test_a_red_gate_says_how_to_undo_exactly_this_landing(self) -> None:
        bad = self.work("05-bad", "bad.txt", "one\n")
        self.commit(bad, "app.txt", "BROKEN\n", "break")
        self.commit(bad, "bad.txt", "two\n", "and more")
        self.finish(bad)
        before = self.head()

        done = self.braid("land", "05-bad")
        self.assertEqual(done.returncode, 5, done.stderr)
        self.assertIn(f"git -C {self.repo} reset --hard {before}", done.stdout)
        self.assertNotEqual(self.head(), before)
        self.assertFalse(self.landed("05-bad"))
        self.assertTrue(self.has("refs/heads/worker/auth/05-bad"))

        undo = re.search(r"git (-C \S+ reset --hard \w+)", done.stdout)
        assert undo
        git(*undo[1].split(), cwd=self.home)
        self.assertEqual(self.head(), before)


class Reap(Landing):
    # e2e.sh: "reaping" — from the trunk, against the base the worker was cut from.
    def test_a_landed_worker_is_reaped_from_anywhere(self) -> None:
        worktree = self.work("01-login", "login.txt", "login\n")
        self.braid("land", "01-login")
        git("checkout", "-q", "main", cwd=self.repo)

        done = self.braid("reap", "01-login")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertFalse(worktree.exists())
        self.assertFalse(self.has("refs/heads/worker/auth/01-login"))
        self.assertTrue(self.landed("01-login"))
        self.assertEqual((self.repo / ".braid/run/reports/auth/01-login.md").read_text(), "Did 01-login.\n")
        self.assertEqual((self.home / "archived").read_text(), f"{worktree} True\n")
        self.assertNotIn(str(worktree), git("worktree", "list", cwd=self.repo))
        # The last worker of the repository takes its emptied folders along.
        self.assertFalse(worktree.parent.parent.exists())
        self.assertTrue(worktree.parent.parent.parent.is_dir())

    def test_work_not_landed_is_kept_unless_forced(self) -> None:
        self.work("05-bad", "bad.txt", "bad\n")
        done = self.braid("reap", "05-bad")
        self.assertEqual(done.returncode, 1)
        self.assertIn("braid land 05-bad", done.stderr)
        self.assertTrue(self.has("refs/heads/worker/auth/05-bad"))

        done = self.braid("reap", "--force", "05-bad")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("1 commit", done.stdout)
        self.assertFalse(self.has("refs/heads/worker/auth/05-bad"))
        self.assertFalse(self.landed("05-bad"))

    def test_a_worker_with_no_commits_is_not_called_landed(self) -> None:
        worktree = self.ready("09-fresh")
        done = self.braid("reap", "09-fresh")
        self.assertEqual(done.returncode, 1)
        self.assertIn("made no commits", done.stderr)
        self.assertEqual(self.braid("reap", "--force", "09-fresh").returncode, 0)
        self.assertFalse(worktree.exists())
        self.assertFalse(self.landed("09-fresh"))

    # Old bug: reap --force recorded nothing.
    def test_force_on_a_landed_worker_still_records_it(self) -> None:
        self.work("01-login", "login.txt", "login\n")
        self.braid("land", "01-login")
        git("update-ref", "-d", "refs/braid/landed/auth/01-login", cwd=self.repo)
        self.assertEqual(self.braid("reap", "--force", "01-login").returncode, 0)
        self.assertTrue(self.landed("01-login"))

    # Old bug: a stale worker in a long build could be reaped.
    def test_a_worker_not_stopped_is_not_reaped(self) -> None:
        worktree = self.work("01-login", "login.txt", "login\n")
        self.braid("land", "01-login")
        self.working(worktree)
        self.aged(worktree)
        done = self.braid("reap", "01-login")
        self.assertEqual(done.returncode, 1)
        self.assertIn("stale", done.stderr)
        self.assertTrue(worktree.exists())

    def test_teardown_runs_while_the_worktree_still_exists(self) -> None:
        self.write(".braid/hooks/teardown", '#!/bin/sh\nls "$BRAID_WORKTREE/login.txt" > "$HOME/torn"\n').chmod(0o755)
        git("add", "-A", cwd=self.repo)
        git("commit", "-q", "-m", "a teardown", cwd=self.repo)
        worktree = self.work("01-login", "login.txt", "login\n")
        self.braid("land", "01-login")
        self.assertEqual(self.braid("reap", "01-login").returncode, 0)
        self.assertEqual((self.home / "torn").read_text(), f"{worktree}/login.txt\n")

    # e2e.sh: "a wave" — teardown names what setup made, once the worktree it describes is going.
    def test_teardown_is_given_the_key_setup_was(self) -> None:
        for name in ("setup", "teardown"):
            self.write(f".braid/hooks/{name}", f'#!/bin/sh\necho "$BRAID_WORKER_KEY" >> "$HOME/{name}"\n').chmod(0o755)
        git("add", "-A", cwd=self.repo)
        git("commit", "-q", "-m", "setup and teardown", cwd=self.repo)
        self.work("05-bad", "bad.txt", "bad\n")
        self.assertEqual(self.braid("reap", "--force", "05-bad").returncode, 0)
        self.assertEqual((self.home / "teardown").read_text(), (self.home / "setup").read_text())

    # e2e.sh: "a launcher that owns the worktree".
    def test_a_launcher_that_removes_the_worktree_is_forgotten_first(self) -> None:
        self.write(".config/braid/plugins/launcher/greedy/plugin.py", GREEDY, self.home)
        config = self.home / ".config/braid/config.ini"
        config.write_text(config.read_text().replace("launcher = detached", "launcher = greedy"))
        worktree = self.work("07-greedy", "greedy.txt", "greedy\n")
        self.assertEqual(self.braid("land", "07-greedy").returncode, 0)

        done = self.braid("reap", "07-greedy")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(self.landed("07-greedy"))
        self.assertFalse(self.has("refs/heads/worker/auth/07-greedy"))
        self.assertNotIn(str(worktree), git("worktree", "list", cwd=self.repo))


class Feature(Landing):
    """A feature of two slices, both built; braid reap --feature finishes it."""

    def setUp(self) -> None:
        super().setUp()
        for slice_id in ("03-audit", "05-bad", "06-leaky", "07-greedy", "09-fresh"):
            git("rm", "-q", f"docs/specs/auth/{slice_id}.md", cwd=self.repo)
        self.team("no", "none")
        self.write(".braid/hooks/teardown-feature", '#!/bin/sh\necho "$BRAID_FEATURE $(git branch --show-current)" > "$HOME/torn"\n').chmod(0o755)
        git("add", "-A", cwd=self.repo)
        git("commit", "-q", "-m", "chore: two slices, and a feature teardown", cwd=self.repo)

    def team(self, keep_slices: str, audit: str) -> None:
        self.write(
            ".braid/config.ini", (f"schema = 1\nsource = files\nkeep_slices = {keep_slices}\nreview = none\naudit = {audit}\n[source]\nfolder = docs/specs\n")
        )

    def built(self) -> None:
        for slice_id, file in (("01-login", "login.txt"), ("02-session", "session.txt")):
            self.work(slice_id, file, f"{slice_id}\n")
            self.assertEqual(self.braid("land", slice_id).returncode, 0)
            self.assertEqual(self.braid("reap", slice_id).returncode, 0)

    # e2e.sh: "a feature that is finished".
    def test_a_finished_feature_is_torn_down_and_its_slices_removed(self) -> None:
        self.work("01-login", "login.txt", "login\n")
        self.braid("land", "01-login")
        done = self.braid("reap", "--feature", "auth")
        self.assertEqual(done.returncode, 1)
        self.assertIn("braid reap 01-login", done.stderr)
        self.braid("reap", "01-login")
        done = self.braid("reap", "--feature", "auth")
        self.assertEqual(done.returncode, 1)
        self.assertIn("not landed: 02-session", done.stderr)

        self.work("02-session", "session.txt", "session\n")
        self.braid("land", "02-session")
        self.braid("reap", "02-session")
        self.assertIn("braid reap --feature auth", self.braid("status", "auth").stdout)
        main = self.head("main")
        done = self.braid("reap", "--feature", "auth")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual((self.home / "torn").read_text(), "auth feat/auth\n")
        self.assertEqual(git("for-each-ref", "refs/braid/", cwd=self.repo), "")
        self.assertIn("braid status <feature>", self.braid("status").stdout)
        self.assertFalse((self.repo / "docs/specs/auth").exists())
        self.assertEqual(git("show", "--name-status", "--format=%s", "HEAD", cwd=self.repo).split("\n")[0], "chore(auth): remove its slices")
        self.assertEqual(git("show", "HEAD~1:docs/specs/auth/01-login.md", cwd=self.repo), (git("show", "main:docs/specs/auth/01-login.md", cwd=self.repo)))
        self.assertEqual(self.head("main"), main)
        self.assertEqual(git("status", "--porcelain", cwd=self.repo), "")

    def test_a_red_gate_finishes_nothing(self) -> None:
        self.built()
        self.write("app.txt", "BROKEN\n")
        done = self.braid("reap", "--feature", "auth")
        self.assertEqual(done.returncode, 1)
        self.assertIn("the gate exited 1", done.stderr)
        self.assertFalse((self.home / "torn").exists())
        self.assertTrue(self.landed("01-login"))

    def test_a_required_audit_must_say_land(self) -> None:
        self.team("no", "required")
        git("commit", "-q", "-am", "chore: audit required", cwd=self.repo)
        self.built()
        done = self.braid("reap", "--feature", "auth")
        self.assertEqual(done.returncode, 1)
        self.assertIn("audit.md", done.stderr)
        self.assertIn("braid audit auth", done.stderr)
        self.write(".braid/run/audit.md", "verdict: fix\nsession.txt: too short\n")
        done = self.braid("reap", "--feature", "auth")
        self.assertEqual(done.returncode, 1)
        self.assertIn("verdict: fix", done.stderr)
        self.assertFalse((self.home / "torn").exists())
        self.assertTrue((self.repo / "docs/specs/auth").is_dir())

        self.write(".braid/run/audit.md", "verdict: land\n")
        done = self.braid("reap", "--feature", "auth")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertFalse((self.repo / "docs/specs/auth").exists())

    def test_keep_slices_keeps_them(self) -> None:
        self.team("yes", "none")
        git("commit", "-q", "-am", "chore: keep the slices", cwd=self.repo)
        self.built()
        before = self.head()
        done = self.braid("reap", "--feature", "auth")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.head(), before)
        self.assertTrue((self.repo / "docs/specs/auth/01-login.md").is_file())
        self.assertFalse(self.landed("01-login"))

    # e2e.sh: "a feature that is finished" — a repository with nothing to tear down still finishes.
    def test_without_a_feature_teardown_it_still_finishes(self) -> None:
        git("rm", "-q", ".braid/hooks/teardown-feature", cwd=self.repo)
        git("commit", "-q", "-m", "chore: nothing to tear down", cwd=self.repo)
        self.built()
        done = self.braid("reap", "--feature", "auth")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertFalse((self.repo / "docs/specs/auth").exists())
        self.assertEqual(git("for-each-ref", "refs/braid/", cwd=self.repo), "")

    def test_a_feature_is_not_finished_on_main(self) -> None:
        self.built()
        git("checkout", "-q", "main", cwd=self.repo)
        done = self.braid("reap", "--feature", "auth")
        self.assertEqual(done.returncode, 1)
        self.assertIn("never touches main", done.stderr)

    def test_issues_are_left_for_the_source_to_close(self) -> None:
        self.assertFalse(supports(plugin(Source, "github"), "remove"))


if __name__ == "__main__":
    unittest.main()
