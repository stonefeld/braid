import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import cast

from braid.plugins import Agent
from braid.plugins.contract import check
from braid.plugins.loader import BUILTIN, Found, load

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = "# Worker contract\n\nYou never touch the remote.\n"


def claude() -> Agent:
    return cast(Agent, load(Found("agent", "claude", "braid", BUILTIN / "agent" / "claude"))())


class Command(unittest.TestCase):
    def test_keeps_its_contract(self) -> None:
        self.assertEqual(check("agent", type(claude())), [])

    def test_braid_plugin_test_is_green(self) -> None:
        done = subprocess.run([str(ROOT / "bin" / "braid"), "plugin", "test", "agent", "claude"], capture_output=True, text=True, env=dict(os.environ))
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertIn("keeps its contract", done.stdout)

    def test_a_seat_runs_the_model_and_effort_it_was_given_unattended(self) -> None:
        seat = claude().command(Path("/w"), "p", "opus", "high")
        self.assertEqual(seat[0], "claude")
        self.assertEqual(seat[-1], "p")
        self.assertIn("--model opus", " ".join(seat))
        self.assertIn("--effort high", " ".join(seat))
        self.assertIn("--permission-mode bypassPermissions", " ".join(seat))
        self.assertNotIn("-p", seat)

    def test_headless_prints_rather_than_opening_the_terminal_ui(self) -> None:
        headless = claude().headless_command(Path("/w"), "p", "opus", "high")
        self.assertEqual(headless[:2], ["claude", "-p"])
        self.assertIn("--effort high", " ".join(headless))

    def test_an_unset_effort_or_model_is_left_to_claude(self) -> None:
        for build in (claude().command, claude().headless_command):
            plain = build(Path("/w"), "p", None, None)
            self.assertNotIn("--effort", plain)
            self.assertNotIn("--model", plain)

    def test_the_catalog_is_the_aliases_that_never_age(self) -> None:
        models = claude().models()
        assert models is not None
        self.assertEqual([m.name for m in models], ["opus", "sonnet", "haiku", "fable"])
        self.assertTrue(all(m.retires is None for m in models))

    def test_a_skill_is_a_slash_command_and_the_contract_comes_from_a_hook(self) -> None:
        self.assertEqual(claude().skill_prefix, "/")
        self.assertTrue(claude().injects_contract)


class Hooks(unittest.TestCase):
    def setUp(self) -> None:
        self.worktree = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.worktree, True)
        self.git("init", "-q", "-b", "bot/01-login")
        (self.worktree / ".gitignore").write_text(".braid/\n")
        self.git("add", ".gitignore")
        self.git("commit", "-q", "-m", "first")
        self.run_dir = self.worktree / ".braid" / "run"
        self.run_dir.mkdir(parents=True)
        (self.run_dir / "contract.md").write_text(CONTRACT)
        (self.run_dir / "slice.md").write_text("# Login\n\nBuild the login.\n")
        claude().prepare(self.worktree)

    def git(self, *args: str) -> None:
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=self.worktree, check=True, capture_output=True)

    def hook(self, event: str, payload: object) -> str:
        """Run the hook exactly as it is registered, the way Claude Code runs it."""
        settings = json.loads(self.settings().read_text())
        command = settings["hooks"][event][0]["hooks"][0]["command"]
        done = subprocess.run(["sh", "-c", command], input=json.dumps(payload), capture_output=True, text=True, cwd=self.worktree)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        return done.stdout

    def settings(self) -> Path:
        seat = claude().command(self.worktree, "p", None, None)
        return Path(seat[seat.index("--settings") + 1])

    def context(self) -> str:
        return json.loads(self.hook("SessionStart", {"cwd": str(self.worktree)}))["hookSpecificOutput"]["additionalContext"]

    def test_only_a_prepared_worktree_gets_the_hooks(self) -> None:
        self.assertNotIn("--settings", claude().command(Path("/elsewhere"), "p", None, None))
        self.assertTrue(self.settings().is_relative_to(self.run_dir))
        hooks = json.loads(self.settings().read_text())["hooks"]
        self.assertEqual(sorted(hooks), ["PreToolUse", "SessionStart", "Stop"])
        self.assertEqual(hooks["PreToolUse"][0]["matcher"], "Bash")

    def test_the_contract_and_the_slice_reach_a_worker_on_any_branch(self) -> None:
        context = self.context()
        self.assertIn("never touch the remote", context)
        self.assertIn("# Your assigned slice", context)
        self.assertIn("Build the login.", context)

    def test_a_worker_with_no_slice_is_told_to_ask(self) -> None:
        (self.run_dir / "slice.md").unlink()
        self.assertIn("No assigned slice", self.context())

    def test_house_rules_arrive_with_the_contract(self) -> None:
        (self.run_dir / "contract.md").write_text(CONTRACT + "\n## House rules\n\nNever migrate the shared schema.\n")
        self.assertIn("Never migrate the shared schema.", self.context())

    def test_long_house_rules_are_pointed_at_so_the_context_stays_inline(self) -> None:
        (self.run_dir / "contract.md").write_text(CONTRACT + "\n## House rules\n\n" + "Every rule here matters, and this one is long. " * 200)
        context = self.context()
        self.assertLessEqual(len(context), 9000)
        self.assertIn("never touch the remote", context)
        self.assertIn("read them now, in .braid/run/contract.md", context)
        self.assertIn("It is in .braid/run/slice.md", context)

    def test_a_contract_too_long_for_anything_is_pointed_at_whole(self) -> None:
        (self.run_dir / "contract.md").write_text(CONTRACT + "Long. " * 2000)
        context = self.context()
        self.assertLessEqual(len(context), 9000)
        self.assertIn("did not fit here", context)

    def test_a_stop_from_a_subdirectory_judges_the_whole_worktree(self) -> None:
        subdir = self.worktree / "web" / "app"
        subdir.mkdir(parents=True)
        (subdir / "page.txt").write_text("x\n")
        self.git("add", "web")
        self.git("commit", "-q", "-m", "feat: page")
        (self.run_dir / "report.md").write_text("did it\n")
        (self.worktree / "stray.txt").write_text("y\n")

        stop = json.loads(self.hook("Stop", {"cwd": str(subdir)}))
        self.assertEqual(stop["decision"], "block")
        self.assertIn("state=dirty", (self.run_dir / "status").read_text())

        self.hook("Stop", {"cwd": str(subdir), "stop_hook_active": True})
        self.assertIn("state=dirty", (self.run_dir / "status").read_text())

        (self.worktree / "stray.txt").unlink()
        self.assertEqual(self.hook("Stop", {"cwd": str(subdir), "stop_hook_active": True}), "")
        status = (self.run_dir / "status").read_text()
        self.assertIn("state=done\nbranch=bot/01-login\n", status)
        self.assertFalse((subdir / ".braid").exists())

    def test_a_clean_stop_without_a_report_says_so(self) -> None:
        self.assertEqual(self.hook("Stop", {"cwd": str(self.worktree)}), "")
        self.assertIn("state=done-no-report", (self.run_dir / "status").read_text())

    def test_the_registered_guard_treats_the_session_as_a_worker(self) -> None:
        payload = {"tool_name": "Bash", "cwd": str(self.worktree), "tool_input": {"command": "git " + "push origin HEAD"}}
        self.assertEqual(json.loads(self.hook("PreToolUse", payload))["hookSpecificOutput"]["permissionDecision"], "deny")


if __name__ == "__main__":
    unittest.main()
