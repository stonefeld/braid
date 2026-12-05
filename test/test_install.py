import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHIPPED = ("bin", "braid", "plugins", "VERSION", "install.sh")


def tree(root: Path) -> dict[str, str]:
    """Every path under `root`, with a link's target or a file's hash, to compare two moments."""
    found: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        rel = str(path.relative_to(root))
        if path.is_symlink():
            found[rel] = "-> " + os.readlink(path)
        elif path.is_file():
            found[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
        else:
            found[rel] = "dir"
    return found


def release(version: str) -> Path:
    """A copy of this checkout as a release would ship it, with a skill and a version of its own."""
    source = Path(tempfile.mkdtemp()) / "braid-release"
    source.mkdir()
    for part in SHIPPED:
        if (ROOT / part).is_dir():
            shutil.copytree(ROOT / part, source / part, ignore=shutil.ignore_patterns("__pycache__"))
        else:
            shutil.copy2(ROOT / part, source / part)
    (source / "VERSION").write_text(version + "\n")
    (source / "skills" / "braid-demo").mkdir(parents=True)
    (source / "skills" / "braid-demo" / "SKILL.md").write_text("---\nname: braid-demo\n---\n")
    return source


class Machine(unittest.TestCase):
    """A machine of its own for each test: HOME, XDG_* and the prefix all live under `self.root`."""

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp())
        self.home = self.root / "home"
        self.home.mkdir()
        self.bin = self.root / "bin"
        self.data = self.home / ".local" / "share" / "braid"
        self.env = {
            **os.environ,
            "HOME": str(self.home),
            "XDG_DATA_HOME": str(self.home / ".local" / "share"),
            "XDG_CONFIG_HOME": str(self.home / ".config"),
            "XDG_STATE_HOME": str(self.home / ".local" / "state"),
            "TMPDIR": str(self.root),
        }

    def install(self, source: Path, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        command = ["sh", str(source / "install.sh"), "--prefix", str(self.bin), *args]
        return subprocess.run(command, capture_output=True, text=True, env={**self.env, **env}, cwd=self.root)

    def braid(self, *args: str, cwd: Path = Path()) -> subprocess.CompletedProcess[str]:
        command = [str(self.bin / "braid"), *args]
        return subprocess.run(command, capture_output=True, text=True, env=self.env, cwd=cwd if cwd != Path() else self.root)


class Install(Machine):
    def test_installs_from_a_checkout_and_runs_through_the_link(self) -> None:
        done = self.install(ROOT)

        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue((self.bin / "braid").is_symlink())
        self.assertEqual(list(self.data.rglob("__pycache__")), [])
        self.assertEqual(self.braid("version").stdout, (ROOT / "VERSION").read_text())
        self.assertNotEqual(self.braid("no-such-command").returncode, 0)
        self.assertNotEqual((self.data / "REF").read_text().strip(), "")

    def test_a_second_install_changes_nothing(self) -> None:
        (self.home / ".claude").mkdir()
        source = release("1.0.0")
        self.install(source)
        first = tree(self.root)

        done = self.install(source)

        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(tree(self.root), first)

    def test_honours_the_ref_the_bootstrapper_hands_it(self) -> None:
        done = self.install(ROOT, "--no-symlink", BRAID_INSTALL_REF="v9.9.9")

        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual((self.data / "REF").read_text(), "v9.9.9\n")
        self.assertFalse(self.bin.exists())

    # e2e.sh: "install" — what VERSION alone cannot say: the tag, or main a week after it.
    def test_doctor_names_what_it_was_installed_from_and_whether_that_is_a_release(self) -> None:
        version = (ROOT / "VERSION").read_text().strip()
        self.install(ROOT, BRAID_INSTALL_REF="main")
        self.assertRegex(self.braid("doctor").stdout, rf"(?m)^  warn +braid {version} from main, not a release$")
        self.install(ROOT, BRAID_INSTALL_REF=f"v{version}")
        self.assertRegex(self.braid("doctor").stdout, rf"(?m)^  ok +braid {version} from v{version}$")

    def test_the_manifest_hashes_every_file_braid_shipped(self) -> None:
        self.install(ROOT)

        lines = [line.split("  ", 1) for line in (self.data / "manifest").read_text().splitlines()]
        listed = {path: digest for digest, path in lines}
        installed = {k: v for k, v in tree(self.data).items() if v != "dir" and k not in ("manifest", "REF")}
        self.assertEqual(listed, installed)

    def test_an_unknown_argument_is_refused_and_help_is_not(self) -> None:
        self.assertEqual(self.install(ROOT, "--nope").returncode, 1)
        self.assertEqual(self.install(ROOT, "--help").returncode, 0)

    def test_the_bootstrapper_hands_over_only_the_stable_flags(self) -> None:
        handover = re.findall(r"(?m)^\s*(?:\[.*\]\s*\|\|\s*)?set -- (.*)$", (ROOT / "install.sh").read_text())
        flags = {flag for line in handover for flag in re.findall(r"--[a-z-]+", line)}
        self.assertEqual(flags, {"--prefix", "--no-symlink"})

    def test_parses_as_posix_sh(self) -> None:
        self.assertEqual(subprocess.run(["sh", "-n", str(ROOT / "install.sh")]).returncode, 0)


class Skills(Machine):
    def test_linked_into_the_shared_directory_and_each_agent_present(self) -> None:
        (self.home / ".claude").mkdir()

        self.install(release("1.0.0"))

        shared = self.home / ".agents" / "skills" / "braid-demo"
        self.assertEqual(os.readlink(shared), str(self.data / "skills" / "braid-demo"))
        self.assertEqual(os.readlink(self.home / ".claude" / "skills" / "braid-demo"), "../../.agents/skills/braid-demo")
        self.assertFalse((self.home / ".codex").exists())

    def test_no_agent_on_the_machine_leaves_no_mark(self) -> None:
        self.install(release("1.0.0"))

        self.assertFalse((self.home / ".agents").exists())

    def test_an_agent_whose_skills_directory_is_the_shared_one(self) -> None:
        (self.home / ".agents" / "skills").mkdir(parents=True)
        (self.home / ".codex").mkdir()
        (self.home / ".codex" / "skills").symlink_to("../.agents/skills")

        done = self.install(release("1.0.0"))

        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual((self.home / ".codex" / "skills" / "braid-demo" / "SKILL.md").read_text(), "---\nname: braid-demo\n---\n")

    def test_a_directory_of_someone_s_own_is_left_alone(self) -> None:
        (self.home / ".claude" / "skills" / "braid-demo").mkdir(parents=True)

        self.install(release("1.0.0"))

        self.assertFalse((self.home / ".claude" / "skills" / "braid-demo").is_symlink())


class Upgrade(Machine):
    def setUp(self) -> None:
        super().setUp()
        self.install(release("1.0.0"))
        self.config = self.home / ".config" / "braid"
        self.config.mkdir(parents=True)
        (self.config / "config.ini").write_text("[braid]\nschema = 1\n")

    def test_replaces_braid_and_keeps_and_tests_a_fork(self) -> None:
        self.assertEqual(self.braid("plugin", "fork", "agent", "claude").returncode, 0)
        kept = tree(self.config)
        outside = {name: tree(Path(os.environ[name])) for name in ("HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME")}

        done = self.braid("upgrade", "--from", str(release("2.0.0")))

        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.braid("version").stdout, "2.0.0\n")
        self.assertEqual(tree(self.config), kept)
        self.assertIn("braid 1.0.0 → 2.0.0", done.stdout)
        self.assertRegex(done.stdout, r"agent claude at .*/\.config/braid/plugins/agent/claude keeps its contract")
        self.assertEqual({name: tree(Path(os.environ[name])) for name in outside}, outside)

    def test_lists_the_plugins_that_broke_and_leaves_the_repository_alone(self) -> None:
        repo = self.root / "repo"
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        own = repo / ".braid" / "plugins" / "agent" / "mine"
        own.mkdir(parents=True)
        (own / "plugin.py").write_text("api = 0\n")
        kept = tree(repo / ".braid")

        done = self.braid("upgrade", "--from", str(release("2.0.0")), cwd=repo)

        self.assertEqual(done.returncode, 1)
        self.assertEqual(self.braid("version").stdout, "2.0.0\n")
        self.assertIn("agent mine", done.stderr)
        self.assertEqual(tree(repo / ".braid"), kept)

    def test_an_edit_in_place_is_saved_before_it_is_replaced(self) -> None:
        edited = self.data / "plugins" / "builtin" / "agent" / "codex" / "plugin.py"
        edited.write_text(edited.read_text() + "# mine\n")

        done = self.braid("upgrade", "--from", str(release("2.0.0")))

        self.assertEqual(done.returncode, 0, done.stderr)
        saved = list((self.home / ".local" / "state" / "braid" / "replaced").glob("*/plugins/builtin/agent/codex/plugin.py"))
        self.assertEqual(len(saved), 1)
        self.assertTrue(saved[0].read_text().endswith("# mine\n"))
        self.assertNotIn("# mine", edited.read_text())
        self.assertIn(str(saved[0]), done.stdout)

    def test_refuses_a_braid_install_sh_did_not_install(self) -> None:
        done = subprocess.run([str(ROOT / "bin" / "braid"), "upgrade", "--from", str(ROOT)], capture_output=True, text=True, env=self.env)

        self.assertEqual(done.returncode, 1)
        self.assertIn("not installed by install.sh", done.stderr)
