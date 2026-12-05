import ast
import os
import pty
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from braid.commands import COMMANDS

ROOT = Path(__file__).resolve().parents[1]
BRAID = str(ROOT / "bin" / "braid")


def braid(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([BRAID, *args], capture_output=True, text=True)


class Dispatcher(unittest.TestCase):
    def test_version_prints_the_version_file(self) -> None:
        done = braid("version")
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, (ROOT / "VERSION").read_text(), ""))

    def test_runs_through_a_symlink(self) -> None:
        link = Path(tempfile.mkdtemp()) / "braid"
        link.symlink_to(BRAID)
        done = subprocess.run([str(link), "version"], capture_output=True, text=True)
        self.assertEqual(done.stdout, (ROOT / "VERSION").read_text())

    def test_help_lists_every_command_module(self) -> None:
        done = braid("help")
        for module in (ROOT / "braid" / "commands").glob("[!_]*.py"):
            self.assertRegex(done.stdout, rf"(?m)^  {module.stem} +\S")
        self.assertEqual(braid().stdout, done.stdout)

    def test_unknown_command_names_the_closest_one_in_one_line(self) -> None:
        done = braid("verison")
        self.assertEqual(done.returncode, 1)
        self.assertEqual(done.stdout, "")
        self.assertEqual(done.stderr, "error: unknown command 'verison' — did you mean 'version'?\n")

    def test_a_braid_error_is_one_line_and_exit_1(self) -> None:
        done = braid("version", "extra")
        self.assertEqual((done.returncode, done.stderr.count("\n")), (1, 1))
        self.assertNotIn("Traceback", done.stderr)


class Arguments(unittest.TestCase):
    def in_empty_folder(self, *args: str) -> subprocess.CompletedProcess[str]:
        folder = Path(tempfile.mkdtemp())
        done = subprocess.run([BRAID, *args], capture_output=True, text=True, cwd=folder)
        self.assertEqual(list(folder.iterdir()), [], f"braid {' '.join(args)} wrote something")
        return done

    # compat.sh: "flags and the help that describes them" — the usage is the help.
    def test_every_command_answers_help_with_its_usage_and_runs_nothing(self) -> None:
        for name in COMMANDS:
            with self.subTest(name):
                done = self.in_empty_folder(name, "--help")
                self.assertEqual((done.returncode, done.stdout, done.stderr.count("\n")), (1, "", 1))
                self.assertIn(f"braid {name}", done.stderr)

    def test_every_flag_a_command_parses_is_in_its_usage_and_the_reverse(self) -> None:
        for name in COMMANDS:
            with self.subTest(name):
                usage = self.in_empty_folder(name, "--help").stderr
                self.assertEqual(_parsed_flags(ROOT / "braid" / "commands" / f"{name}.py"), set(re.findall(r"--[a-z][a-z-]*", usage)) - {"--help"})

    # e2e.sh: "the shape of an argument".
    def test_a_flag_that_takes_a_value_does_not_take_the_next_flag(self) -> None:
        self.assertIn("--workers takes a number", self.in_empty_folder("wave", "auth", "--workers", "--check").stderr)
        self.assertIn("--timeout takes a number", self.in_empty_folder("wait", "--timeout").stderr)


class Python(unittest.TestCase):
    def braid_with(self, python3: str, path: str = "") -> subprocess.CompletedProcess[str]:
        bin_dir = Path(tempfile.mkdtemp())
        if python3:
            (bin_dir / "python3").write_text("#!/bin/sh\n" + python3)
            (bin_dir / "python3").chmod(0o755)
        env = {**os.environ, "PATH": str(bin_dir) + path}
        return subprocess.run(["/bin/sh", BRAID, "version"], capture_output=True, text=True, env=env)

    def test_too_old_a_python_is_named(self) -> None:
        done = self.braid_with("echo 3.8\n", ":/usr/bin:/bin")
        self.assertEqual(done.returncode, 1)
        self.assertIn("3.9 or newer", done.stderr)
        self.assertIn("is 3.8", done.stderr)

    def test_no_python_is_said(self) -> None:
        done = self.braid_with("")
        self.assertEqual(done.returncode, 1)
        self.assertIn("no python3 on PATH", done.stderr)


class Output(unittest.TestCase):
    SCRIPT = f"import sys; sys.path.insert(0, {str(ROOT)!r}); from braid import ui; ui.progress('working'); ui.result('done')"

    def test_progress_is_silent_through_a_pipe(self) -> None:
        done = subprocess.run([sys.executable, "-c", self.SCRIPT], capture_output=True, text=True)
        self.assertEqual((done.stdout, done.stderr), ("done\n", ""))

    def test_progress_reaches_a_terminal(self) -> None:
        leader, follower = pty.openpty()
        subprocess.run([sys.executable, "-c", self.SCRIPT], stdout=subprocess.DEVNULL, stderr=follower, check=True)
        self.assertIn(b"working", os.read(leader, 1024))
        os.close(follower)
        os.close(leader)


def _parsed_flags(module: Path) -> set[str]:
    """The flags a command compares its arguments with, leaving out those it hands to git."""
    found: set[str] = set()
    pending: list[ast.AST] = [node for node in ast.walk(ast.parse(module.read_text())) if isinstance(node, ast.Compare)]
    while pending:
        node = pending.pop()
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and re.fullmatch(r"--[a-z][a-z-]*", node.value):
            found.add(node.value)
        elif not isinstance(node, ast.Call):
            pending.extend(ast.iter_child_nodes(node))
    return found
