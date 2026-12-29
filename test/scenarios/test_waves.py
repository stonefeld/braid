import contextlib
import io
import os
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from braid.commands import status
from test.scenarios.fixture import Repository, git

BLOCKED = "# {id}\n\n```braid\ncomplexity: low\nsetup: no\nblocked-by: {blockers}\n```\n\nDo it.\n"


class Wave(Repository):
    """A feature of four slices: three in wave 1, and 04-e2e in wave 2, built on 01-login."""

    def setUp(self) -> None:
        super().setUp()
        for slice_id, blockers in (("02-session", ""), ("03-logout", ""), ("04-e2e", "01-login")):
            self.write(f"docs/specs/auth/{slice_id}.md", BLOCKED.format(id=slice_id, blockers=blockers))
        git("add", "-A", cwd=self.repo)
        git("commit", "-q", "-m", "slices", cwd=self.repo)

    def launched(self) -> list[str]:
        root = self.home / ".braid/worktrees/project/auth"
        return sorted(path.name for path in root.iterdir()) if root.is_dir() else []

    def waited(self) -> None:
        done = self.braid("wait", "auth", "--timeout", "60")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def reaped(self, slice_id: str) -> None:
        git("update-ref", f"refs/braid/landed/auth/{slice_id}", "HEAD", cwd=self.repo)
        git("worktree", "remove", "--force", str(self.worktree(slice_id)), cwd=self.repo)
        git("branch", "-D", f"worker/auth/{slice_id}", cwd=self.repo)

    # e2e.sh: "a wave".
    def test_a_wave_launches_its_slices_once(self) -> None:
        done = self.braid("wave", "auth", "1")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.launched(), ["01-login", "02-session", "03-logout"])

        # Fresh branches stand where they were cut, an ancestor of the feature branch: that is not landed.
        self.waited()
        out = self.braid("status", "auth").stdout
        self.assertIn("wave 1: 3 ready", out)
        self.assertNotRegex(out, r"wave 1:.*landed")
        self.assertIn("braid land 01-login", out)

        again = self.braid("wave", "auth", "1")
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertIn("01-login: already launched", again.stdout)
        self.assertEqual(self.launched(), ["01-login", "02-session", "03-logout"])

    def test_a_wave_whose_blockers_have_not_landed_is_refused_naming_them(self) -> None:
        done = self.braid("wave", "auth", "2")
        self.assertEqual(done.returncode, 1)
        self.assertIn("04-e2e needs 01-login", done.stderr)
        self.assertEqual(self.launched(), [])

    def test_no_more_workers_than_the_machine_takes(self) -> None:
        done = self.braid("wave", "auth", "--workers", "2")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.launched(), ["01-login", "02-session"])
        self.assertIn("1 waiting for a slot: 03-logout", done.stdout)

    def test_a_wave_number_the_plan_does_not_have(self) -> None:
        done = self.braid("wave", "auth", "9")
        self.assertEqual(done.returncode, 1)
        self.assertIn("auth has 2 waves", done.stderr)

    def test_a_slice_that_could_not_launch_fails_the_wave_but_not_the_rest(self) -> None:
        self.write(".braid/hooks/setup", '#!/bin/sh\n[ "$BRAID_SLICE" != 02-session ]\n').chmod(0o755)
        git("add", "-A", cwd=self.repo)
        git("commit", "-q", "-m", "setup", cwd=self.repo)
        done = self.braid("wave", "auth", "1")
        self.assertEqual(done.returncode, 1)
        self.assertIn("02-session", done.stderr)
        self.assertEqual(self.launched(), ["01-login", "03-logout"])

    # e2e.sh: "what next".
    def test_what_next(self) -> None:
        self.braid("wave", "auth", "1")
        self.waited()
        for slice_id in ("01-login", "02-session", "03-logout"):
            self.reaped(slice_id)
        out = self.braid("status", "auth").stdout
        self.assertIn("wave 1: 3 landed", out)
        self.assertIn("wave 2: 1 todo", out)
        self.assertIn("braid wave auth 2", out)

    def test_a_worker_whose_commits_are_in_the_branch_has_landed_and_waits_for_its_reap(self) -> None:
        worktree = self.spawn()
        self.stopped(worktree)
        (worktree / "login.txt").write_text("login\n")
        git("add", "-A", cwd=worktree)
        git("commit", "-q", "-m", "feat: login", cwd=worktree)
        git("merge", "-q", "--ff-only", "worker/auth/01-login", cwd=self.repo)
        out = self.braid("status", "auth").stdout
        self.assertIn("wave 1: 1 landed, 2 todo", out)
        self.assertIn("braid reap 01-login", out)

    def test_status_without_workers_or_feature(self) -> None:
        done = self.braid("status")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("no workers", done.stdout)
        self.assertIn("braid status <feature>", done.stdout)

    def test_status_knows_the_feature_of_the_branch_it_stands_on(self) -> None:
        self.assertEqual(self.braid("plan", "auth").returncode, 0)
        done = self.braid("status", cwd=self.repo / "docs")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout, self.braid("status", "auth").stdout)
        self.assertIn("feature auth", done.stdout)
        self.assertIn("next → braid wave auth 1", done.stdout)

        # Another worktree is another branch, and another feature.
        other = self.repo.parent / "billing"
        git("worktree", "add", "-q", "-b", "feat/billing", str(other), cwd=self.repo)
        self.write("docs/specs/billing/01-invoice.md", BLOCKED.format(id="01-invoice", blockers=""), where=other)
        self.assertEqual(self.braid("plan", "billing", cwd=other).returncode, 0)
        self.assertIn("next → braid wave billing 1", self.braid("status", cwd=other).stdout)
        self.assertIn("next → braid wave auth 1", self.braid("status").stdout)

    def test_the_feature_is_known_from_its_workers_and_after_the_last_is_reaped(self) -> None:
        self.stopped(self.spawn())
        self.assertIn("feature auth", self.braid("status").stdout)
        self.reaped("01-login")
        self.assertIn("wave 1: 1 landed, 2 todo", self.braid("status").stdout)

    def test_a_feature_started_before_braid_wrote_it_down_is_known_from_its_workers(self) -> None:
        self.stopped(self.spawn())
        git("config", "--unset", "branch.feat/auth.braid-feature", cwd=self.repo)
        other = self.repo.parent / "billing"
        git("worktree", "add", "-q", "-b", "feat/billing", str(other), cwd=self.repo)
        self.write("docs/specs/billing/01-invoice.md", BLOCKED.format(id="01-invoice", blockers=""), where=other)
        self.assertEqual(self.braid("spawn", "billing", "01-invoice", cwd=other).returncode, 0)
        self.stopped(self.home / ".braid/worktrees/project/billing/01-invoice")

        out = self.braid("status").stdout
        self.assertIn("feature auth", out)
        self.assertNotIn("01-invoice", out)
        self.assertNotIn("01-invoice", self.braid("wait").stdout)

    def test_the_trunk_belongs_to_no_feature(self) -> None:
        git("checkout", "-q", "main", cwd=self.repo)
        self.assertEqual(self.braid("plan", "auth").returncode, 0)
        self.assertIn("braid status <feature>", self.braid("status").stdout)

    def test_status_in_a_workers_worktree_says_where_its_feature_is(self) -> None:
        worktree = self.spawn()
        self.stopped(worktree)
        (worktree / "login.txt").write_text("login\n")
        git("add", "-A", cwd=worktree)
        git("commit", "-q", "-m", "feat: login", cwd=worktree)
        out = self.braid("status", cwd=worktree).stdout
        self.assertIn("feature auth", out)
        self.assertIn("wave 1: 1 ready, 2 todo", out)

    def test_status_says_the_waves_while_a_worker_is_working(self) -> None:
        worktree = self.spawn()
        self.stopped(worktree)
        (worktree / ".braid/run/status").unlink()
        out = self.braid("status").stdout
        self.assertIn("wave 1: 1 working, 2 todo", out)
        self.assertIn("next → braid wait", out)

    def test_a_feature_with_no_slices_has_not_landed(self) -> None:
        self.write("docs/specs/billing/prd.md", "The design.\n")
        out = self.braid("status", "billing").stdout
        self.assertNotIn("landed", out)
        self.assertIn("next → braid design billing", out)

    def test_wait_gives_up_after_its_timeout(self) -> None:
        worktree = self.spawn()
        self.stopped(worktree)
        (worktree / ".braid/run/status").unlink()
        done = self.braid("wait", "--timeout", "0")
        self.assertEqual(done.returncode, 3)
        self.assertIn("working", done.stdout)
        self.assertIn("run braid wait again", done.stderr)

    # The old status forked about ninety processes for eight workers.
    def test_status_and_wait_name_a_file_two_workers_both_changed(self) -> None:
        for slice_id, name in (("01-login", "auth.py"), ("02-session", "auth.py"), ("03-logout", "logout.py")):
            worktree = self.spawn(slice_id)
            self.stopped(worktree)
            self.write(name, f"# {slice_id}\n", where=worktree)
            git("add", "-A", cwd=worktree)
            git("commit", "-q", "-m", slice_id, cwd=worktree)

        for out in (self.braid("status", "auth").stdout, self.braid("wait", "auth", "--timeout", "60").stdout):
            self.assertRegex(out, r"auth\.py\s+01-login, 02-session")
            self.assertNotIn("logout.py", out)

    def test_status_starts_at_most_two_processes_a_worker(self) -> None:
        for n in range(5, 10):
            self.write(f"docs/specs/auth/0{n}-more.md", BLOCKED.format(id=f"0{n}-more", blockers=""))
        git("add", "-A", cwd=self.repo)
        git("commit", "-q", "-m", "more", cwd=self.repo)
        ids = ["01-login", "02-session", "03-logout", *(f"0{n}-more" for n in range(5, 10))]
        for slice_id in ids:
            self.stopped(self.spawn(slice_id))

        calls: list[list[str]] = []
        real = subprocess.run

        def counted(command: list[str], *args: object, **kwargs: object) -> object:
            calls.append(command)
            return real(command, *args, **kwargs)  # type: ignore[call-overload]

        here = Path.cwd()
        os.chdir(self.repo)
        try:
            with mock.patch.dict(os.environ, {"HOME": str(self.home)}), mock.patch("subprocess.run", counted):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    status.run(["auth"])
        finally:
            os.chdir(here)
        self.assertEqual(out.getvalue().count("done-no-report"), 8, out.getvalue())
        # Two a worker, and one for the overlap of every worker cut from the same branch.
        self.assertLessEqual(len(calls), 2 * len(ids) + 1, "\n".join(" ".join(call) for call in calls))


if __name__ == "__main__":
    unittest.main()
