import subprocess
import tempfile
import unittest
from pathlib import Path

from braid.errors import BraidError
from braid.run import git, run


class Run(unittest.TestCase):
    def test_returns_stripped_stdout(self) -> None:
        self.assertEqual(run("sh", "-c", "echo '  out  '; echo"), "out")

    def test_failure_raises_carrying_stderr(self) -> None:
        with self.assertRaises(BraidError) as caught:
            run("sh", "-c", "echo oops >&2; exit 3")
        self.assertIn("oops", str(caught.exception))
        self.assertEqual(caught.exception.stderr, "oops\n")

    def test_a_missing_program_is_a_braid_error(self) -> None:
        with self.assertRaises(BraidError):
            run("braid-no-such-program")


class Git(unittest.TestCase):
    def test_runs_in_cwd(self) -> None:
        repo = Path(tempfile.mkdtemp()).resolve()
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        self.assertEqual(git("rev-parse", "--show-toplevel", cwd=repo), str(repo))

    def test_failure_carries_gits_stderr(self) -> None:
        with self.assertRaises(BraidError) as caught:
            git("rev-parse", "HEAD", cwd=tempfile.mkdtemp())
        self.assertIn("not a git repository", caught.exception.stderr)
