import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from braid.errors import BraidError
from braid.plugins.contract import check
from test.builtin.launcher.stubbed import COMMAND, Stubbed, launcher


class Tmux(Stubbed):
    def setUp(self) -> None:
        super().setUp()
        self.plugin = launcher("tmux")()
        self.session = f"{self.worktree.parent.name}-agent-02-api".replace(".", "_")

    def test_keeps_the_launcher_contract(self) -> None:
        self.assertEqual(check("launcher", launcher("tmux")), [])

    def test_available_is_whether_tmux_is_on_path(self) -> None:
        self.assertFalse(self.plugin.available())
        self.stub("tmux")
        self.assertTrue(self.plugin.available())

    def test_launch_starts_a_detached_session_named_after_the_worktree_in_a_login_shell(self) -> None:
        self.stub("tmux")
        self.plugin.launch(self.worktree, "worker/rewrite/02-api", COMMAND)
        shell = "agent --flag 'it'\"'\"'s \"$HOME\"'"
        self.assertEqual(self.calls(), [["tmux", "new-session", "-d", "-s", self.session, "-c", str(self.worktree), "bash", "-lc", shell]])

    def test_launch_forget_and_send_name_the_same_session(self) -> None:
        self.stub("tmux")
        self.plugin.launch(self.worktree, "worker/rewrite/02-api", COMMAND)
        self.plugin.forget(self.worktree)
        self.plugin.send(self.worktree, "go on")
        sessions = [call[call.index("-s") + 1] if "-s" in call else call[call.index("-t") + 1] for call in self.calls()]
        self.assertEqual({name.strip("=:") for name in sessions}, {self.session})

    def test_a_failed_launch_names_the_call(self) -> None:
        self.stub("tmux")
        self.reply("new-session", 1)
        with self.assertRaisesRegex(BraidError, "tmux new-session"):
            self.plugin.launch(self.worktree, "agent-02-api", COMMAND)

    def test_forget_kills_exactly_the_worker_s_session(self) -> None:
        self.stub("tmux")
        self.reply("kill-session", 1)
        self.plugin.forget(self.worktree)
        self.assertEqual(self.calls(), [["tmux", "kill-session", "-t", f"={self.session}"]])

    def test_send_types_the_text_literally_then_enter_into_exactly_the_worker_s_session(self) -> None:
        self.stub("tmux")
        self.plugin.send(self.worktree, "-n go on")
        target = f"={self.session}:"
        self.assertEqual(self.calls(), [["tmux", "send-keys", "-t", target, "-l", "--", "-n go on"], ["tmux", "send-keys", "-t", target, "Enter"]])

    def test_has_a_terminal_and_leaves_the_worktree_alone(self) -> None:
        self.assertEqual((self.plugin.headless, self.plugin.owns_worktree), (False, False))


class TmuxForReal(unittest.TestCase):
    """The old bug: `kill-session -t agent-02-api` matched by prefix and killed `agent-02-api-tests`."""

    def test_forget_leaves_a_session_whose_name_starts_with_the_worker_s(self) -> None:
        if not subprocess.run(["sh", "-c", "command -v tmux"], capture_output=True).stdout:
            self.skipTest("no tmux")
        # A server of its own, under /tmp: a socket path past ~100 bytes does not bind.
        socket = tempfile.mkdtemp(dir="/tmp", prefix="braid-tmux-")
        self.addCleanup(shutil.rmtree, socket, True)
        env = mock.patch.dict(os.environ, {"TMUX_TMPDIR": socket})
        env.start()
        os.environ.pop("TMUX", None)
        self.addCleanup(env.stop)
        self.addCleanup(subprocess.run, ["tmux", "kill-server"], capture_output=True)

        subprocess.run(["tmux", "new-session", "-d", "-s", "rewrite-02-api-tests", "sleep 60"], check=True)
        launcher("tmux")().forget(Path("/wt/rewrite/02-api"))
        listed = subprocess.run(["tmux", "list-sessions", "-F", "#S"], capture_output=True, text=True).stdout
        self.assertEqual(listed.split(), ["rewrite-02-api-tests"])
