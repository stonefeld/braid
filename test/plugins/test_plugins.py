import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Optional
from unittest import mock

from braid.errors import BraidError
from braid.plugins.base import Agent, Launcher, supports
from braid.plugins.contract import check
from braid.plugins.loader import plugin

ROOT = Path(__file__).resolve().parents[2]

AGENT = """
from pathlib import Path
from typing import Optional
from unittest import mock

from braid.plugins.base import Agent

api = 1


class Plugin(Agent):
    def available(self) -> bool:
        return True

    def command(self, worktree: Optional[Path], prompt: str, model: Optional[str], effort: Optional[str]) -> list[str]:
        return ["stub", *([model] if model else []), prompt]
"""


class Plugins(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.home = self.tmp / "home"
        self.install = self.tmp / "braid"
        shutil.copytree(ROOT / "braid", self.install / "braid", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(ROOT / "bin", self.install / "bin")
        shutil.copy(ROOT / "VERSION", self.install / "VERSION")
        self.repo = self.tmp / "repo"
        self.git("init", "-q", str(self.repo), cwd=self.tmp)
        self.builtin = self.install / "plugins" / "builtin"
        self.machine = self.home / ".config" / "braid" / "plugins"
        self.repository = self.repo / ".braid" / "plugins"

    def git(self, *args: str, cwd: Optional[Path] = None) -> None:
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd or self.repo, check=True, capture_output=True)

    def braid(self, *args: str, cwd: Optional[Path] = None) -> subprocess.CompletedProcess[str]:
        env = {**os.environ, "HOME": str(self.home)}
        return subprocess.run([str(self.install / "bin" / "braid"), "plugin", *args], cwd=cwd or self.repo, capture_output=True, text=True, env=env)

    def plugin(self, where: Path, kind: str = "agent", name: str = "stub", body: str = AGENT) -> Path:
        folder = where / kind / name
        folder.mkdir(parents=True)
        (folder / "plugin.py").write_text(body)
        return folder

    def listed(self, cwd: Optional[Path] = None) -> list[str]:
        done = self.braid("list", cwd=cwd)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        return [" ".join(line.split()) for line in done.stdout.splitlines()]

    def test_first_match_wins_repository_then_machine_then_braid(self) -> None:
        for where in (self.repository, self.machine, self.builtin):
            self.plugin(where)
        self.assertEqual(self.listed(), ["agent stub repository shadows machine, braid"])
        shutil.rmtree(self.repository)
        self.assertEqual(self.listed(), ["agent stub machine shadows braid"])
        shutil.rmtree(self.machine)
        self.assertEqual(self.listed(), ["agent stub braid"])

    def test_a_worktree_finds_the_primary_checkouts_plugins(self) -> None:
        self.git("commit", "-q", "--allow-empty", "-m", "first")
        self.git("worktree", "add", "-q", str(self.tmp / "worker"))
        self.plugin(self.repository)
        self.assertEqual(self.listed(cwd=self.tmp / "worker"), ["agent stub repository"])

    def test_outside_a_repository_there_is_no_repository_plugin(self) -> None:
        self.plugin(self.machine, "launcher", "mine")
        self.assertEqual(self.listed(cwd=self.home), ["launcher mine machine"])

    def test_another_api_is_refused_naming_the_folder(self) -> None:
        folder = self.plugin(self.machine, body=AGENT.replace("api = 1", "api = 2"))
        done = self.braid("test", "agent", "stub")
        self.assertEqual(done.returncode, 1)
        self.assertIn(str(folder), done.stderr)
        self.assertIn("api 2", done.stderr)

    def test_a_plugin_missing_a_required_member_fails_its_test_with_the_members_name(self) -> None:
        self.plugin(self.machine, body=AGENT.split("    def command")[0])
        done = self.braid("test", "agent", "stub")
        self.assertEqual(done.returncode, 1)
        self.assertIn("missing required member 'command'", done.stdout)

    def test_a_plugin_with_private_files_beside_it_passes(self) -> None:
        folder = self.plugin(self.repository, body=AGENT.replace('"stub"', "helper.NAME") + "\nfrom . import helper\n")
        (folder / "helper.py").write_text("NAME = 'stub'\n")
        done = self.braid("test", "agent", "stub")
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ["helper.py", "plugin.py"])

    def test_new_writes_a_skeleton_that_passes_its_contract_tests_outside_braid(self) -> None:
        for kind in ("agent", "launcher", "source"):
            with self.subTest(kind):
                done = self.braid("new", kind, "mine")
                self.assertEqual((done.returncode, done.stderr), (0, ""))
                self.assertTrue((self.machine / kind / "mine" / "plugin.py").is_file())
                done = self.braid("test", kind, "mine")
                self.assertEqual((done.returncode, done.stderr), (0, ""), done.stdout)
        self.assertFalse(self.builtin.exists())

    def test_new_refuses_a_plugin_that_exists(self) -> None:
        self.plugin(self.machine, name="mine")
        done = self.braid("new", "agent", "mine")
        self.assertEqual(done.returncode, 1)
        self.assertIn(str(self.machine / "agent" / "mine"), done.stderr)

    def test_fork_then_diff_shows_a_change_to_the_builtin(self) -> None:
        builtin = self.plugin(self.builtin)
        done = self.braid("fork", "agent", "stub")
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        fork = self.machine / "agent" / "stub"
        self.assertEqual((fork / "forked-from").read_text(), (ROOT / "VERSION").read_text())
        self.assertEqual(self.listed(), ["agent stub machine shadows braid"])
        self.assertNotIn("+", self.braid("diff", "agent", "stub").stdout)
        (builtin / "plugin.py").write_text(AGENT + "# changed upstream\n")
        done = self.braid("diff", "agent", "stub")
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertIn("\n+# changed upstream\n", done.stdout)
        self.assertNotIn("forked-from", done.stdout.replace(f"fork of braid {(ROOT / 'VERSION').read_text().strip()}", ""))

    def test_fork_needs_a_builtin_and_no_fork_yet(self) -> None:
        self.assertIn("no built-in", self.braid("fork", "agent", "stub").stderr)
        self.plugin(self.builtin)
        self.assertEqual(self.braid("fork", "agent", "stub").returncode, 0)
        self.assertEqual(self.braid("fork", "agent", "stub").returncode, 1)

    def test_drop_removes_the_machines_copy_only(self) -> None:
        self.plugin(self.builtin)
        self.braid("fork", "agent", "stub")
        self.assertEqual(self.braid("drop", "agent", "stub").returncode, 0)
        self.assertEqual(self.listed(), ["agent stub braid"])
        self.assertEqual(self.braid("drop", "agent", "stub").returncode, 1)
        self.assertTrue((self.builtin / "agent" / "stub").is_dir())

    def test_a_name_is_one_folder(self) -> None:
        self.plugin(self.machine)
        victim = self.plugin(self.home, "elsewhere", "victim")
        done = self.braid("drop", "agent", "../../../../elsewhere/victim")
        self.assertEqual(done.returncode, 1)
        self.assertTrue(victim.is_dir())

    def test_an_unknown_kind_or_subcommand_is_named(self) -> None:
        self.assertIn("'agnet'", self.braid("new", "agnet", "x").stderr)
        self.assertIn("'lsit'", self.braid("lsit").stderr)
        self.assertEqual(self.braid("list", "extra").returncode, 1)

    def test_loading_leaves_no_bytecode_in_the_repository(self) -> None:
        folder = self.plugin(self.repository)
        self.assertEqual(self.braid("test", "agent", "stub").returncode, 0)
        self.assertEqual([p.name for p in folder.iterdir()], ["plugin.py"])


class Load(unittest.TestCase):
    def test_the_engine_gets_an_instance_or_an_error_naming_what_is_missing(self) -> None:
        home = Path(tempfile.mkdtemp()).resolve()
        folder = home / ".config" / "braid" / "plugins" / "agent"
        (folder / "whole").mkdir(parents=True)
        (folder / "whole" / "plugin.py").write_text(AGENT)
        (folder / "half").mkdir()
        (folder / "half" / "plugin.py").write_text(AGENT.split("    def command")[0])
        cwd = os.getcwd()
        os.chdir(home)
        try:
            with mock.patch.dict(os.environ, {"HOME": str(home)}):
                self.assertEqual(plugin(Agent, "whole").command(home, "go", None, None), ["stub", "go"])
                with self.assertRaisesRegex(BraidError, r"half lacks the required command"):
                    plugin(Agent, "half")
        finally:
            os.chdir(cwd)


class Supports(unittest.TestCase):
    def test_an_optional_member_is_supported_only_when_overridden(self) -> None:
        class Mine(Launcher):
            def available(self) -> bool:
                return True

            def launch(self, worktree: Path, title: str, command: list[str]) -> None:
                pass

            def send(self, worktree: Path, text: str) -> None:
                pass

        self.assertTrue(supports(Mine(), "send"))
        self.assertFalse(supports(Mine(), "forget"))


class Contract(unittest.TestCase):
    def test_an_agent_that_drops_the_prompt_or_the_model_fails(self) -> None:
        class Deaf(Agent):
            def available(self) -> bool:
                return True

            def command(self, worktree: Optional[Path], prompt: str, model: Optional[str], effort: Optional[str]) -> list[str]:
                return ["deaf"]

        problems = check("agent", Deaf)
        self.assertTrue(any("prompt" in p for p in problems), problems)
        self.assertTrue(any("model" in p for p in problems), problems)

    def test_an_agent_must_start_a_seat_that_is_not_a_worker(self) -> None:
        class WorkerOnly(Agent):
            def available(self) -> bool:
                return True

            def command(self, worktree: Optional[Path], prompt: str, model: Optional[str], effort: Optional[str]) -> list[str]:
                assert worktree is not None
                return ["w", *([model] if model else []), str(worktree / "x"), prompt]

        self.assertEqual(check("agent", WorkerOnly), ["command fails for a seat that is not a worker: AssertionError"])

    def test_an_agent_that_takes_efforts_must_pass_one_on(self) -> None:
        class Effortless(Agent):
            def available(self) -> bool:
                return True

            def command(self, worktree: Optional[Path], prompt: str, model: Optional[str], effort: Optional[str]) -> list[str]:
                return ["e", *([model] if model else []), prompt]

            def efforts(self) -> list[str]:
                return ["low", "high"]

        self.assertEqual([p for p in check("agent", Effortless) if "effort" in p], ["command drops the effort 'low'"])
