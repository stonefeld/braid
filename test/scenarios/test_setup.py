import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Optional
from unittest import mock

from braid.commands import init
from braid.domain import config, schema, seat
from braid.errors import BraidError

ROOT = Path(__file__).resolve().parents[2]
BRAID = str(ROOT / "bin" / "braid")
STUB = """
import sys
from pathlib import Path
from typing import Optional
from braid.plugins.base import Agent

api = 1


class Stub(Agent):
    skill_prefix = "/"

    def available(self) -> bool:
        return True

    def command(self, worktree: Optional[Path], prompt: str, model: Optional[str], effort: Optional[str]) -> list[str]:
        return [sys.executable, "-c", "import sys; open('.braid/run/seen', 'w').write(sys.argv[1])", prompt]
"""
# Codex's cache of its catalog: one model listed, and a hidden one being retired in its favour.
CATALOG = {
    "models": [
        {"slug": "gpt-new", "visibility": "list", "supported_reasoning_levels": [{"effort": "high"}]},
        {"slug": "gpt-old", "visibility": "hide", "upgrade": {"model": "gpt-new", "retirement_at": "2027-01-31T00:00:00Z"}},
    ]
}


def git(*args: str, cwd: Path) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, check=True, capture_output=True)


class Tty(io.StringIO):
    def isatty(self) -> bool:
        return True


class Machine(unittest.TestCase):
    """A HOME, a repository, and a PATH holding git, python3 and the agents a test puts there, nothing else."""

    def setUp(self) -> None:
        base = Path(tempfile.mkdtemp()).resolve()
        self.home, self.repo, self.bin = base / "home", base / "repo", base / "bin"
        for folder in (self.home, self.repo, self.bin):
            folder.mkdir()
        (self.bin / "python3").symlink_to(sys.executable)
        (self.bin / "git").symlink_to(shutil.which("git") or "git")
        git("init", "-q", "-b", "feat/auth", cwd=self.repo)
        git("commit", "-q", "--allow-empty", "-m", "initial", cwd=self.repo)

        self.env = {"HOME": str(self.home), "PATH": str(self.bin), "CODEX_HOME": str(base / "codex")}
        self.env.update({k: v for k, v in os.environ.items() if k.startswith(("XDG_", "TMPDIR", "BRAID_TEST"))})
        patch = mock.patch.dict(os.environ, self.env, clear=True)
        patch.start()
        self.addCleanup(patch.stop)

    def agent(self, name: str, version: str = "1.0") -> None:
        path = self.bin / name
        path.write_text(f"#!/bin/sh\necho '{version}'\n")
        path.chmod(0o755)

    def write(self, path: Path, text: str) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def braid(self, *args: str, cwd: Optional[Path] = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run([BRAID, *args], cwd=cwd or self.repo, capture_output=True, text=True, env=self.env, stdin=subprocess.DEVNULL)

    def files(self) -> dict[str, str]:
        found: dict[str, str] = {}
        for root in (self.home, self.repo):
            for path in sorted(root.rglob("*")):
                # macOS's own Python caches its bytecode under the HOME it is given.
                parts = path.relative_to(root).parts
                if ".git" not in parts and parts[:2] != ("Library", "Caches"):
                    found[str(path)] = path.read_text() if path.is_file() else "dir"
        return found

    def home_config(self) -> Path:
        return self.home / ".config/braid/config.ini"


# e2e.sh: "what setup writes into braid.sh, and what reads it back", as init writing .braid/.
class Init(Machine):
    def test_writes_the_machine_and_the_repository_and_both_read_back(self) -> None:
        self.agent("claude")
        self.agent("codex")
        done = self.braid("init", "--yes")
        self.assertEqual(done.returncode, 0, done.stderr)

        machine = self.home_config().read_text()
        self.assertTrue(machine.startswith("schema = 1\nagent = claude\n"), machine)
        self.assertRegex(machine, rf"(?m)^max_workers = {max(1, min(4, (os.cpu_count() or 2) // 2))}$")
        self.assertRegex(machine, r"(?m)^launcher = detached$")
        for name in config.SEATS:
            self.assertIn(f"[{name}]\nmodel = default\neffort = default\nskill = ", machine)
        for level in config.COMPLEXITIES:
            self.assertIn(f"[{level}]\nmodel = default\neffort = default\n", machine)
        self.assertIn("skill = braid-design", machine)

        team = (self.repo / ".braid/config.ini").read_text()
        for key in ("schema", "source", "keep_slices", "review", "audit"):
            self.assertRegex(team, rf"(?m)^{key} = \S+$")
        self.assertTrue((self.repo / ".braid/hooks").is_dir())
        self.assertEqual((self.repo / ".braid/.gitignore").read_text().split(), ["local.ini", "run/"])

        settings = config.load(self.repo)
        for name in config.SEATS:
            self.assertEqual(seat.resolve(settings, name).agent_name, "claude")
        self.assertEqual(self.braid("config").returncode, 0)

    def test_twice_changes_nothing(self) -> None:
        self.agent("claude")
        self.assertEqual(self.braid("init", "--yes").returncode, 0)
        before = self.files()
        done = self.braid("init", "--yes")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.files(), before)
        self.assertIn("nothing to write", done.stdout)

    def test_what_is_there_is_kept_and_only_what_is_missing_is_added(self) -> None:
        self.agent("claude")
        self.write(self.home_config(), "agent = codex\n")
        self.write(self.repo / ".braid/.gitignore", "run/\nmine")
        done = self.braid("init", "--yes")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.home_config().read_text(), "agent = codex\n")
        self.assertEqual((self.repo / ".braid/.gitignore").read_text(), "run/\nmine\nlocal.ini\n")
        self.assertNotIn("config/braid", done.stdout)

    def test_without_a_terminal_it_asks_for_yes_and_writes_nothing(self) -> None:
        self.agent("claude")
        done = self.braid("init")
        self.assertEqual(done.returncode, 1)
        self.assertIn("--yes", done.stderr)
        self.assertFalse((self.repo / ".braid").exists())
        self.assertFalse(self.home_config().exists())

    def test_outside_a_git_repository_is_an_error(self) -> None:
        self.agent("claude")
        done = self.braid("init", "--yes", cwd=self.home)
        self.assertEqual(done.returncode, 1)
        self.assertIn("not in a git repository", done.stderr)
        self.assertFalse(self.home_config().exists())

    def test_with_no_agent_installed_it_names_the_ones_braid_has(self) -> None:
        done = self.braid("init", "--yes")
        self.assertEqual(done.returncode, 1)
        self.assertRegex(done.stderr, "no agent .* claude, codex, cursor-agent")

    def test_from_a_worktree_it_writes_into_the_primary_checkout(self) -> None:
        self.agent("claude")
        worktree = self.repo.parent / "worker"
        git("worktree", "add", "-q", "-b", "agent/01", str(worktree), cwd=self.repo)
        self.assertEqual(self.braid("init", "--yes", cwd=worktree).returncode, 0)
        self.assertTrue((self.repo / ".braid/config.ini").is_file())
        self.assertFalse((worktree / ".braid").exists())


class Profiles(Machine):
    def setUp(self) -> None:
        super().setUp()
        self.agent("claude")
        self.write(self.repo / ".braid/profiles/fast.ini", "[work]\nmodel = default\n")
        self.write(self.repo / ".braid/profiles/careful.ini", "[work]\neffort = default\n")
        os.chdir(self.repo)
        self.addCleanup(os.chdir, ROOT)

    def answer(self, *lines: str) -> str:
        out = io.StringIO()
        with mock.patch.object(sys, "stdin", Tty("".join(f"{line}\n" for line in lines))), mock.patch.object(sys, "stdout", out):
            init.run([])
        return out.getvalue()

    def test_a_person_chooses_one_of_the_profiles_the_repository_offers(self) -> None:
        self.write(self.repo / ".braid/local.ini", "[design]\nmodel = default\n")
        shown = self.answer("fast", "y")
        self.assertIn("careful, fast", shown)
        self.assertEqual((self.repo / ".braid/local.ini").read_text(), "profile = fast\n[design]\nmodel = default\n")
        self.assertEqual(config.load(self.repo).entries["work.model"].winner.path.name, "fast.ini")

    def test_none_is_an_answer_and_no_writes_nothing(self) -> None:
        self.answer("none", "n")
        self.assertFalse((self.repo / ".braid/local.ini").exists())
        self.assertFalse(self.home_config().exists())

    def test_yes_imposes_none(self) -> None:
        done = self.braid("init", "--yes")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("careful, fast", done.stdout)
        self.assertFalse((self.repo / ".braid/local.ini").exists())

    def test_a_profile_already_chosen_is_not_asked_again(self) -> None:
        self.write(self.repo / ".braid/local.ini", "profile = careful\n")
        self.answer("y")
        self.assertEqual((self.repo / ".braid/local.ini").read_text(), "profile = careful\n")


class Learn(Machine):
    def setUp(self) -> None:
        super().setUp()
        self.write(self.home / ".config/braid/plugins/agent/stub/plugin.py", STUB)
        self.write(self.home_config(), "agent = stub\n[design]\nmodel = default\neffort = default\nskill = braid-design\n")

    def test_opens_braid_learn_in_the_design_seat(self) -> None:
        done = self.braid("learn")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertRegex(done.stdout, r"^learn +stub .*skill braid-learn")
        seen = (self.repo / ".braid/run/seen").read_text()
        self.assertTrue(seen.startswith("/braid-learn\n"), seen)
        self.assertIn(".braid/hooks/", seen)

    def test_machine_asks_for_the_persons_seats(self) -> None:
        self.assertEqual(self.braid("learn", "--machine").returncode, 0)
        seen = (self.repo / ".braid/run/seen").read_text()
        self.assertTrue(seen.startswith("/braid-learn --machine\n"), seen)
        self.assertIn("~/.config/braid/config.ini", seen)

    def test_anything_else_is_refused(self) -> None:
        self.assertIn("usage: braid learn [--machine]", self.braid("learn", "--hooks").stderr)


# e2e.sh: "install", the doctor parts.
class Doctor(Machine):
    def setUp(self) -> None:
        super().setUp()
        self.agent("claude", "2.0.1 (Claude Code)")
        self.agent("codex")
        self.write(
            self.repo / ".braid/config.ini", "schema = 1\nsource = files\nkeep_slices = no\nreview = none\naudit = none\n" + "[source]\nfolder = docs/specs\n"
        )
        sections = "".join(f"[{s}]\nmodel = default\neffort = default\nskill = braid-{s}\n" for s in ("design", "orchestrate", "work"))
        self.write(self.home_config(), "schema = 1\nagent = claude\nmax_workers = 2\nlauncher = detached\n" + sections)

    def test_reports_versions_agents_launchers_and_seats(self) -> None:
        done = self.braid("doctor")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertRegex(done.stdout, r"(?m)^  ok +git \d+\.\d+")
        self.assertRegex(done.stdout, rf"(?m)^  ok +python {sys.version_info[0]}\.{sys.version_info[1]}")
        self.assertRegex(done.stdout, r"(?m)^  ok +agent claude 2\.0\.1 \(Claude Code\)$")
        self.assertRegex(done.stdout, r"(?m)^  info +agent cursor-agent is not installed$")
        self.assertRegex(done.stdout, r"(?m)^  ok +launcher detached$")
        self.assertRegex(done.stdout, r"(?m)^  info +launcher tmux is not available$")
        self.assertRegex(done.stdout, r"(?m)^  ok +design +claude ")
        self.assertNotRegex(done.stdout, r"(?m)^  \S+ +review")

    def test_a_configuration_error_fails_and_names_its_line(self) -> None:
        self.write(self.repo / ".braid/local.ini", "[work]\nmodle = x\n")
        done = self.braid("doctor")
        self.assertEqual(done.returncode, 1)
        self.assertIn("local.ini:2: unknown key 'work.modle'", done.stdout)

    def test_a_seat_whose_agent_is_not_installed_fails(self) -> None:
        self.write(self.repo / ".braid/local.ini", "[work]\nagent = cursor-agent\nmodel = default\n")
        done = self.braid("doctor")
        self.assertEqual(done.returncode, 1)
        self.assertRegex(done.stdout, r"(?m)^  fail +work .*cursor-agent is not installed")

    def test_each_agent_s_checkout_probe_is_reported(self) -> None:
        done = self.braid("doctor")
        self.assertRegex(done.stdout, r"(?m)^  warn +codex has not been asked to trust this repository")

    # e2e.sh: "a feature that is finished" — a hook braid does not list is a hook nobody can tell is ignored.
    def test_the_repository_s_hooks_are_listed_and_a_missing_gate_is_named(self) -> None:
        self.write(self.repo / ".braid/hooks/teardown-feature", "#!/bin/sh\n").chmod(0o755)
        done = self.braid("doctor")
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertRegex(done.stdout, r"(?m)^  ok +hook teardown-feature: \S+/\.braid/hooks/teardown-feature$")
        self.assertRegex(done.stdout, r"(?m)^  info +no setup hook$")
        self.assertRegex(done.stdout, r"(?m)^  warn +no gate hook .*ADR 0004")

        for name in ("setup.sh", "setup.py"):
            self.write(self.repo / ".braid/hooks" / name, "#!/bin/sh\n").chmod(0o755)
        done = self.braid("doctor")
        self.assertEqual(done.returncode, 1)
        self.assertRegex(done.stdout, r"(?m)^  fail +2 setup hooks in .*keep one$")

    def test_a_complexity_model_outside_the_catalog_fails(self) -> None:
        self.write(self.repo / ".braid/local.ini", "[high]\nmodel = opsu\n")
        done = self.braid("doctor")
        self.assertEqual(done.returncode, 1)
        self.assertRegex(done.stdout, r"local\.ini:2: high\.model = opsu — claude accepts opus")

    def test_fix_rewrites_a_retiring_codex_model_in_the_file_it_came_from(self) -> None:
        self.write(Path(self.env["CODEX_HOME"]) / "models_cache.json", json.dumps(CATALOG))
        local = self.write(self.repo / ".braid/local.ini", "[work]\nagent = codex\nmodel = gpt-old  # the fast one\n")
        home = self.home_config().read_text()

        done = self.braid("doctor")
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertRegex(done.stdout, r"(?m)^  warn +\S+local\.ini:3: work\.model = gpt-old retires 2027-01-31 — codex names gpt-new; braid doctor --fix")
        self.assertIn("gpt-old", local.read_text())

        done = self.braid("doctor", "--fix")
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertEqual(local.read_text(), "[work]\nagent = codex\nmodel = gpt-new  # the fast one\n")
        self.assertEqual(self.home_config().read_text(), home)
        self.assertIn("-model = gpt-old  # the fast one\n+model = gpt-new  # the fast one", done.stdout)
        self.assertNotIn("retires", self.braid("doctor").stdout)

    def test_fix_leaves_a_line_another_file_overrides(self) -> None:
        self.write(Path(self.env["CODEX_HOME"]) / "models_cache.json", json.dumps(CATALOG))
        self.write(self.home_config(), self.home_config().read_text().replace("[work]\nmodel = default", "[work]\nagent = codex\nmodel = gpt-old"))
        self.write(self.repo / ".braid/local.ini", "[work]\nmodel = gpt-new\n")
        before = self.home_config().read_text()
        done = self.braid("doctor", "--fix")
        self.assertIn("nothing to fix", done.stdout)
        self.assertEqual(self.home_config().read_text(), before)


class Schema(Machine):
    def test_a_file_at_braids_schema_is_left_alone(self) -> None:
        path = self.write(self.repo / ".braid/config.ini", "schema = 1\nreview = none\n")
        self.assertEqual(schema.migrate(path), [])

    def test_each_migration_runs_in_turn_and_the_diff_is_returned(self) -> None:
        path = self.write(self.repo / ".braid/config.ini", "schema = 0\nreview = no\n")

        def step(text: str) -> str:
            return text.replace("schema = 0", "schema = 1").replace("= no", "= none")

        with mock.patch.dict(schema.MIGRATIONS, {"0": step}):
            diff = schema.migrate(path)
        self.assertEqual(path.read_text(), "schema = 1\nreview = none\n")
        self.assertIn("-schema = 0", diff)
        self.assertIn("+review = none", diff)

    def test_a_schema_no_migration_reaches_is_an_error(self) -> None:
        path = self.write(self.repo / ".braid/config.ini", "schema = 7\n")
        with self.assertRaisesRegex(BraidError, "schema 7"):
            schema.migrate(path)
        self.assertEqual(path.read_text(), "schema = 7\n")

    def test_the_machine_file_carries_a_schema_too(self) -> None:
        self.write(self.home_config(), "schema = 1\nagent = claude\n")
        self.assertEqual(config.load(self.repo).get("agent", "work"), "claude")
        self.write(self.home_config(), "schema = 0\n")
        with self.assertRaisesRegex(BraidError, r"config\.ini:1: schema = 0 — expected 1"):
            config.load(self.repo)

    def test_upgrade_migrate_reports_both_files(self) -> None:
        self.write(self.home_config(), "schema = 1\n")
        self.write(self.repo / ".braid/config.ini", "schema = 1\n")
        done = self.braid("upgrade", "--migrate")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("nothing to migrate", done.stdout)


if __name__ == "__main__":
    unittest.main()
