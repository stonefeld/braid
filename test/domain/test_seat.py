import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Optional
from unittest import mock

from braid.domain import config, seat
from braid.errors import BraidError
from braid.plugins.base import Agent, Model

ROOT = Path(__file__).resolve().parents[2]
BRAID = str(ROOT / "bin" / "braid")

# An agent that records what it was started with, and leaves a verdict when its prompt asks for one.
STUB = '''
import sys
from pathlib import Path
from typing import Optional
from braid.plugins.base import Agent, Model

api = 1
SCRIPT = """
import re, sys
from pathlib import Path
Path('.braid/run/seen').write_text('\\\\x00'.join(sys.argv[1:]))
asked = re.search(r'\\\\.braid/run/(review|audit)\\\\.md', sys.argv[1])
if asked:
    Path(asked[0]).write_text('verdict: land\\\\nnothing to fix\\\\n')
"""


class Stub(Agent):
    skill_prefix = "/"

    def available(self) -> bool:
        return True

    def command(self, worktree: Optional[Path], prompt: str, model: Optional[str], effort: Optional[str]) -> list[str]:
        return [sys.executable, "-c", SCRIPT, prompt, str(model), str(effort), "interactive"]

    def headless_command(self, worktree: Optional[Path], prompt: str, model: Optional[str], effort: Optional[str]) -> list[str]:
        return [sys.executable, "-c", SCRIPT, prompt, str(model), str(effort), str(worktree), "headless"]

    def models(self) -> Optional[list[Model]]:
        return [Model("zebra"), Model("yak")]

    def efforts(self) -> list[str]:
        return ["high"]
'''


def git(*args: str, cwd: Path) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, check=True, capture_output=True)


class Fake(Agent):
    def __init__(self, prefix: Optional[str], catalog: Optional[list[Model]] = None) -> None:
        self.skill_prefix = prefix
        self.catalog = catalog

    def available(self) -> bool:
        return True

    def command(self, worktree: Optional[Path], prompt: str, model: Optional[str], effort: Optional[str]) -> list[str]:
        return []

    def models(self) -> Optional[list[Model]]:
        return self.catalog


class Repository(unittest.TestCase):
    def setUp(self) -> None:
        base = Path(tempfile.mkdtemp()).resolve()
        self.home, self.repo = base / "home", base / "repo"
        self.home.mkdir()
        self.repo.mkdir()
        git("init", "-q", "-b", "feat/auth", cwd=self.repo)
        git("commit", "-q", "--allow-empty", "-m", "initial", cwd=self.repo)
        self.write("plugins/agent/stub/plugin.py", STUB)
        self.write(".braid/config.ini", "schema = 1\nreview = required\naudit = none\n")
        self.write("home", "agent = stub\n" + "".join(f"[{s}]\nmodel = zebra\neffort = high\nskill = braid-{s}\n" for s in config.SEATS))
        patch = mock.patch.dict(os.environ, {"HOME": str(self.home)})
        patch.start()
        self.addCleanup(patch.stop)

    def write(self, name: str, text: str) -> None:
        if name.startswith("plugins/"):
            path = self.home / ".config/braid" / name
        else:
            path = self.home / ".config/braid/config.ini" if name == "home" else self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def braid(self, *args: str, cwd: Optional[Path] = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run([BRAID, *args], cwd=cwd or self.repo, capture_output=True, text=True, env={**os.environ, "HOME": str(self.home)})

    def seen(self, cwd: Optional[Path] = None) -> list[str]:
        return ((cwd or self.repo) / ".braid/run/seen").read_text().split("\x00")


class Resolve(Repository):
    def test_a_seat_resolves_from_the_persons_configuration(self) -> None:
        resolved = seat.resolve(config.load(self.repo), "design")
        self.assertEqual(
            (resolved.name, resolved.agent_name, resolved.model, resolved.effort, resolved.skill), ("design", "stub", "zebra", "high", "braid-design")
        )
        self.assertEqual(resolved.where, "~/.config/braid/config.ini:1")

    def test_default_lets_the_cli_choose(self) -> None:
        self.write(".braid/local.ini", "[design]\nmodel = default\neffort = default\n")
        resolved = seat.resolve(config.load(self.repo), "design")
        self.assertEqual((resolved.model, resolved.effort), (None, None))
        self.assertIn("the CLI chooses", seat.line(resolved))

    def test_a_model_outside_the_catalog_names_its_line(self) -> None:
        self.write(".braid/local.ini", "[design]\nmodel = zebar\n")
        with self.assertRaisesRegex(BraidError, r"local.ini:2: design.model = zebar — stub accepts zebra, yak"):
            seat.resolve(config.load(self.repo), "design")

    def test_an_effort_the_agent_does_not_take_names_its_line(self) -> None:
        self.write(".braid/local.ini", "[audit]\neffort = max\n")
        with self.assertRaisesRegex(BraidError, r"local.ini:2: audit.effort = max — stub accepts high"):
            seat.resolve(config.load(self.repo), "audit")

    # agents.sh: cursor-agent names no model and has no effort control of its own.
    def test_an_agent_without_a_catalog_takes_any_model_and_without_efforts_refuses_one(self) -> None:
        self.write(".braid/local.ini", "[design]\nagent = cursor-agent\nmodel = claude-opus-5-high\neffort = default\n")
        self.assertEqual(seat.resolve(config.load(self.repo), "design").model, "claude-opus-5-high")
        self.write(".braid/local.ini", "[design]\nagent = cursor-agent\nmodel = default\neffort = high\n")
        with self.assertRaisesRegex(BraidError, r"local.ini:4: design.effort = high — cursor-agent has no effort control"):
            seat.resolve(config.load(self.repo), "design")

    def test_a_missing_skill_is_an_error(self) -> None:
        self.write("home", "agent = stub\n[review]\nmodel = zebra\neffort = high\n")
        with self.assertRaisesRegex(BraidError, "review.skill is not set"):
            seat.resolve(config.load(self.repo), "review")

    def test_the_line_names_agent_and_where_it_came_from(self) -> None:
        line = seat.line(seat.resolve(config.load(self.repo), "review"))
        self.assertRegex(line, r"^review +stub +model zebra, effort high, skill braid-review +~/.config/braid/config.ini:1$")


class Prompt(unittest.TestCase):
    def seat(self, name: str, skill: str, prefix: Optional[str] = "/") -> seat.Seat:
        return seat.Seat(name, "x", Fake(prefix), None, None, skill, "")

    def test_the_skill_is_invoked_the_way_the_agent_invokes_skills(self) -> None:
        self.assertTrue(seat.prompt(self.seat("design", "grill-me", "$"), "auth").startswith("$grill-me auth\n"))

    def test_a_skill_unknown_to_braid_in_the_review_seat_still_asks_for_the_verdict_file(self) -> None:
        text = seat.prompt(self.seat("review", "my-own-review"), "")
        self.assertTrue(text.startswith("/my-own-review"))
        self.assertIn(".braid/run/review.md", text)
        self.assertIn("verdict: land", text)
        self.assertIn("verdict: fix", text)

    def test_each_seat_names_what_it_must_leave(self) -> None:
        self.assertIn("braid plan --check auth", seat.prompt(self.seat("design", "s"), "auth"))
        self.assertIn("braid land", seat.prompt(self.seat("orchestrate", "s"), "auth"))
        self.assertIn(".braid/run/audit.md", seat.prompt(self.seat("audit", "s"), "auth"))

    # init writes skill = default where nothing is chosen: the seat then invokes no skill at all.
    def test_a_default_skill_invokes_none(self) -> None:
        text = seat.prompt(self.seat("work", "default"), ".braid/run/slice.md")
        self.assertNotIn("default", text)
        self.assertTrue(text.startswith("Commit everything"), text)

    def test_an_agent_without_a_prefix_is_told_the_skill_by_name(self) -> None:
        self.assertIn("'my-own-review'", seat.prompt(self.seat("review", "my-own-review", None), ""))


class Verdict(unittest.TestCase):
    def test_reads_land_or_fix_from_the_first_line(self) -> None:
        path = Path(tempfile.mkdtemp()) / "review.md"
        path.write_text("verdict: fix\nthe test is missing\n")
        self.assertEqual(seat.verdict(path), "fix")

    def test_anything_else_is_an_error(self) -> None:
        path = Path(tempfile.mkdtemp()) / "review.md"
        with self.assertRaisesRegex(BraidError, "no verdict"):
            seat.verdict(path)
        path.write_text("looks fine\n")
        with self.assertRaisesRegex(BraidError, "does not start with 'verdict: land' or 'verdict: fix'"):
            seat.verdict(path)


class Commands(Repository):
    # e2e.sh: "the orchestrator's own seat".
    def test_orchestrate_makes_a_run_folder_nothing_in_it_can_be_committed(self) -> None:
        done = self.braid("orchestrate", "auth")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue((self.repo / ".braid/run").is_dir())
        (self.repo / ".braid/run/verify.log").write_text("a long test run\n")
        status = subprocess.run(["git", "status", "--porcelain", "--", ".braid/run"], cwd=self.repo, capture_output=True, text=True)
        self.assertEqual(status.stdout, "")

    def test_orchestrate_starts_its_agent_here_on_its_skill_and_prints_each_seat(self) -> None:
        done = self.braid("orchestrate", "auth")
        prompt, model, effort, mode = self.seen()[0], self.seen()[-3], self.seen()[-2], self.seen()[-1]
        self.assertTrue(prompt.startswith("/braid-orchestrate auth"))
        self.assertEqual((model, effort, mode), ("zebra", "high", "interactive"))
        self.assertRegex(done.stdout, r"(?m)^orchestrate +stub .* ~/.config/braid/config.ini:1$")
        self.assertRegex(done.stdout, r"(?m)^review +stub .* ~/.config/braid/config.ini:1$")
        self.assertNotRegex(done.stdout, r"(?m)^audit")

    def test_orchestrate_makes_the_feature_its_branchs(self) -> None:
        self.braid("orchestrate", "1842")
        known = subprocess.run(["git", "config", "branch.feat/auth.braid-feature"], cwd=self.repo, capture_output=True, text=True)
        self.assertEqual(known.stdout, "1842\n")

    # e2e.sh: "the two questions, answered" — the model chosen reaches the session, and default lets the CLI choose.
    def test_design_prints_the_model_it_opens_the_session_on(self) -> None:
        self.write(".braid/local.ini", "[design]\nagent = stub\neffort = default\n")
        done = self.braid("design", "auth")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertRegex(done.stdout, r"(?m)^design +stub +model zebra, effort the CLI chooses, skill braid-design +\S+/\.braid/local\.ini:2$")
        self.assertEqual(self.seen()[-3:], ["zebra", "None", "interactive"])
        self.assertIn("braid plan --check auth", self.seen()[0])

    def test_review_runs_headless_in_the_worktree_and_reports_the_verdict(self) -> None:
        worktree = self.repo.parent / "worker"
        git("worktree", "add", "-q", "-b", "agent/01", str(worktree), cwd=self.repo)
        done = self.braid("review", str(worktree))
        self.assertEqual(done.returncode, 0, done.stderr)
        # In the worker's worktree, but not the worker: none of its hooks or sessions are the reviewer's.
        self.assertEqual(self.seen(worktree)[-2:], ["None", "headless"])
        self.assertIn("verdict: land", done.stdout)
        status = subprocess.run(["git", "status", "--porcelain"], cwd=worktree, capture_output=True, text=True)
        self.assertEqual(status.stdout, "")

    def test_audit_runs_on_the_feature_branch(self) -> None:
        done = self.braid("audit", "auth")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("/braid-audit auth", self.seen()[0])
        self.assertIn("verdict: land", done.stdout)

    def test_a_seat_that_leaves_no_verdict_fails(self) -> None:
        self.write(".braid/local.ini", "[audit]\nskill = x\n")
        stub = self.home / ".config/braid/plugins/agent/stub/plugin.py"
        stub.write_text(stub.read_text().replace("Path(asked[0]).write_text", "0 and Path(asked[0]).write_text"))
        done = self.braid("audit", "auth")
        self.assertEqual(done.returncode, 1)
        self.assertIn("no verdict", done.stderr)


if __name__ == "__main__":
    unittest.main()
