import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from typing import Optional
from unittest import mock

from braid.errors import BraidError
from braid.plugins.base import Launcher
from braid.plugins.contract import check
from braid.plugins.loader import Found, load

ROOT = Path(__file__).resolve().parents[1]
COMMAND = ["agent", "--flag", 'it\'s "$HOME"']
# Answers with the reply whose key prefixes its arguments, and logs every call as one JSON line.
STUB = """#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
with open(os.environ["STUB_LOG"], "a") as log:
    log.write(json.dumps([os.path.basename(sys.argv[0]), *args]) + "\\n")
replies = json.load(open(os.path.join(os.path.dirname(sys.argv[0]), "replies.json")))
for key, (code, out) in replies.items():
    if " ".join(args).startswith(key):
        sys.stdout.write(out)
        sys.exit(code)
"""


def launcher(name: str) -> type[Launcher]:
    cls = load(Found("launcher", name, "braid", ROOT / "plugins" / "builtin" / "launcher" / name))
    assert issubclass(cls, Launcher)
    return cls


class Stubbed(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.log = self.tmp / "calls.log"
        self.worktree = self.tmp / "agent-02-api"
        (self.worktree / ".braid" / "run").mkdir(parents=True)
        self.replies: dict[str, tuple[int, str]] = {}
        env = mock.patch.dict(os.environ, {"PATH": f"{self.bin}:/usr/bin:/bin", "STUB_LOG": str(self.log)})
        env.start()
        self.addCleanup(env.stop)

    def stub(self, name: str) -> None:
        (self.bin / "replies.json").write_text(json.dumps(self.replies))
        (self.bin / name).write_text(STUB)
        (self.bin / name).chmod(0o755)

    def reply(self, key: str, code: int, out: object = "") -> None:
        self.replies[key] = (code, out if isinstance(out, str) else json.dumps(out))
        (self.bin / "replies.json").write_text(json.dumps(self.replies))

    def calls(self) -> list[list[str]]:
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text().splitlines()]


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


class Orca(Stubbed):
    def setUp(self) -> None:
        super().setUp()
        self.plugin = launcher("orca")()
        for name in ("ORCA_CLI_COMMAND", "ORCA_DEV_REPO_ROOT", "ORCA_TERMINAL_HANDLE"):
            os.environ.pop(name, None)
        platform = mock.patch("sys.platform", "darwin")
        platform.start()
        self.addCleanup(platform.stop)

    def running(self, name: str = "orca") -> None:
        self.stub(name)
        self.reply("status", 0, {"ok": True, "result": {"runtime": {"reachable": True}}})

    def test_keeps_the_launcher_contract(self) -> None:
        self.assertEqual(check("launcher", launcher("orca")), [])

    def test_available_when_the_app_answers_reachable(self) -> None:
        self.running()
        self.assertTrue(self.plugin.available())
        self.assertEqual(self.calls(), [["orca", "status", "--json"]])

    def test_not_available_when_closed_missing_or_unreadable(self) -> None:
        self.assertFalse(self.plugin.available())
        self.stub("orca")
        self.reply("status", 0, {"ok": True, "result": {"runtime": {"reachable": False}}})
        self.assertFalse(self.plugin.available())
        self.reply("status", 0, "not json")
        self.assertFalse(self.plugin.available())
        self.reply("status", 1)
        self.assertFalse(self.plugin.available())

    def test_on_linux_bare_orca_is_the_screen_reader_and_never_called(self) -> None:
        self.running("orca")
        with mock.patch("sys.platform", "linux"):
            self.assertFalse(self.plugin.available())
            self.assertEqual(self.calls(), [])
            self.running("orca-ide")
            self.assertTrue(self.plugin.available())
            self.assertEqual(self.calls(), [["orca-ide", "status", "--json"]])

    def test_inside_orca_s_own_terminal_on_linux_orca_is_orca(self) -> None:
        self.running("orca")
        with mock.patch("sys.platform", "linux"), mock.patch.dict(os.environ, {"ORCA_TERMINAL_HANDLE": "term_1"}):
            self.assertTrue(self.plugin.available())

    def test_the_cli_named_by_orca_wins(self) -> None:
        self.running("my-orca")
        with mock.patch.dict(os.environ, {"ORCA_CLI_COMMAND": "my-orca"}):
            self.assertTrue(self.plugin.available())
        self.running("orca-dev")
        with mock.patch.dict(os.environ, {"ORCA_DEV_REPO_ROOT": "/src/orca"}):
            self.assertTrue(self.plugin.available())

    def test_launch_waits_for_orca_to_see_the_worktree_then_opens_a_titled_terminal(self) -> None:
        self.running()
        self.reply("terminal create", 0, {"result": {"terminal": {"handle": "term_1", "surface": "visible"}}})
        self.plugin.launch(self.worktree, "agent-02-api", COMMAND)
        selector = f"path:{self.worktree}"
        shell = "agent --flag 'it'\"'\"'s \"$HOME\"'"
        self.assertEqual(
            self.calls(),
            [
                ["orca", "worktree", "show", "--worktree", selector, "--json"],
                ["orca", "terminal", "create", "--worktree", selector, "--title", "agent-02-api", "--command", shell, "--json"],
            ],
        )

    def test_launch_retries_until_orca_s_scan_lands(self) -> None:
        self.running()
        self.reply("worktree show", 1)

        def scanned(seconds: float) -> None:
            self.reply("worktree show", 0)

        with mock.patch("time.sleep", side_effect=scanned) as sleep:
            self.plugin.launch(self.worktree, "agent-02-api", COMMAND)
        sleep.assert_called_once_with(1)
        self.assertEqual([c[1:3] for c in self.calls()], [["worktree", "show"], ["worktree", "show"], ["terminal", "create"]])

    def test_a_failed_terminal_names_the_call(self) -> None:
        self.running()
        self.reply("terminal create", 1)
        with self.assertRaisesRegex(BraidError, "orca terminal create"):
            self.plugin.launch(self.worktree, "agent-02-api", COMMAND)

    def test_launch_without_a_cli_says_how_to_name_one(self) -> None:
        with self.assertRaisesRegex(BraidError, "ORCA_CLI_COMMAND"):
            self.plugin.launch(self.worktree, "agent-02-api", COMMAND)

    def test_owns_the_worktree_and_forget_removes_it(self) -> None:
        self.running()
        self.reply("worktree rm", 1)
        self.plugin.forget(self.worktree)
        self.assertTrue(self.plugin.owns_worktree)
        self.assertEqual(self.calls()[-1], ["orca", "worktree", "rm", "--worktree", f"path:{self.worktree}", "--force", "--json"])

    def test_forget_with_orca_closed_does_nothing(self) -> None:
        self.stub("orca")
        self.reply("status", 1)
        self.plugin.forget(self.worktree)
        self.assertEqual([c[1] for c in self.calls()], ["status"])

    def test_send_types_into_the_worker_s_terminal_and_submits(self) -> None:
        self.running()
        self.reply("terminal list", 0, {"result": {"terminals": [{"handle": "term_7", "worktreePath": str(self.worktree)}]}})
        self.plugin.send(self.worktree, "go on")
        self.assertEqual(
            self.calls(),
            [
                ["orca", "terminal", "list", "--worktree", f"path:{self.worktree}", "--json"],
                ["orca", "terminal", "send", "--terminal", "term_7", "--text", "go on", "--enter", "--json"],
            ],
        )

    def test_send_to_a_worker_with_no_terminal_says_so(self) -> None:
        self.running()
        self.reply("terminal list", 0, {"result": {"terminals": []}})
        with self.assertRaisesRegex(BraidError, "no orca terminal"):
            self.plugin.send(self.worktree, "go on")


class Herdr(Stubbed):
    def setUp(self) -> None:
        super().setUp()
        self.plugin = launcher("herdr")()

    def panes(self, *panes: dict[str, object]) -> None:
        self.reply("pane list", 0, {"result": {"panes": list(panes)}})

    def test_keeps_the_launcher_contract(self) -> None:
        self.assertEqual(check("launcher", launcher("herdr")), [])

    def test_available_probes_the_pane_list_braid_reads(self) -> None:
        self.assertFalse(self.plugin.available())
        self.stub("herdr")
        self.panes()
        self.assertTrue(self.plugin.available())
        self.reply("pane list", 0, {"result": {}})
        self.assertFalse(self.plugin.available())
        self.reply("pane list", 1)
        self.assertFalse(self.plugin.available())

    def test_launch_creates_a_workspace_and_runs_in_its_free_pane(self) -> None:
        self.stub("herdr")
        self.panes({"pane_id": "p1", "cwd": str(self.worktree), "agent": "claude"}, {"pane_id": "p2", "cwd": str(self.worktree)})
        self.plugin.launch(self.worktree, "agent-02-api", COMMAND)
        shell = "agent --flag 'it'\"'\"'s \"$HOME\"'"
        self.assertEqual(
            self.calls(),
            [
                ["herdr", "workspace", "create", "--cwd", str(self.worktree), "--label", "agent-02-api", "--no-focus"],
                ["herdr", "pane", "list"],
                ["herdr", "pane", "run", "p2", shell],
            ],
        )

    def test_launch_with_no_pane_in_the_worktree_says_so(self) -> None:
        self.stub("herdr")
        self.panes({"pane_id": "p1", "cwd": "/elsewhere"})
        with self.assertRaisesRegex(BraidError, "no free herdr pane"):
            self.plugin.launch(self.worktree, "agent-02-api", COMMAND)


class Detached(Stubbed):
    def setUp(self) -> None:
        super().setUp()
        self.plugin = launcher("detached")()

    def test_keeps_the_launcher_contract(self) -> None:
        self.assertEqual(check("launcher", launcher("detached")), [])

    def test_always_available_and_headless(self) -> None:
        self.assertEqual((self.plugin.available(), self.plugin.headless, self.plugin.owns_worktree), (True, True, False))

    def test_launch_returns_at_once_and_logs_to_the_session_log(self) -> None:
        self.stub("agent")
        script = self.bin / "agent"
        script.write_text('#!/bin/sh\nsleep 1\necho "ran in $(pwd): $*"\n')
        started = time.monotonic()
        self.plugin.launch(self.worktree, "agent-02-api", COMMAND)
        self.assertLess(time.monotonic() - started, 1)

        log = self.worktree / ".braid" / "run" / "session.log"
        self.assertEqual(self.wait_for(log, "ran in"), f'ran in {self.worktree}: --flag it\'s "$HOME"\n')

    # agents.sh: "a prompt that is not ASCII" — every agent's command reaches its CLI through this shell.
    def test_a_prompt_that_is_not_ascii_arrives_byte_for_byte(self) -> None:
        spoken = "Implementá el alta — “usuarios” y contraseñas…\nsecond line, with a 'quote' and a $dollar"
        said = self.worktree / "said"
        (self.bin / "agent").write_text(f"#!/bin/sh\nprintf '%s' \"$1\" > {said}\necho said\n")
        (self.bin / "agent").chmod(0o755)
        with mock.patch.dict(os.environ, {"LC_ALL": "en_US.UTF-8"}):
            self.plugin.launch(self.worktree, "agent-02-api", ["agent", spoken])
        self.wait_for(self.worktree / ".braid" / "run" / "session.log", "said")
        self.assertEqual(said.read_bytes(), spoken.encode())

    def wait_for(self, log: Path, text: str) -> Optional[str]:
        for _ in range(100):
            if log.exists() and text in log.read_text():
                return log.read_text()
            time.sleep(0.05)
        return log.read_text() if log.exists() else None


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


if __name__ == "__main__":
    unittest.main()
