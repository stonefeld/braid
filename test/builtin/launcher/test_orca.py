import os
from unittest import mock

from braid.errors import BraidError
from braid.plugins.contract import check
from test.builtin.launcher.stubbed import COMMAND, Stubbed, launcher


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

    def test_launch_waits_for_orca_to_see_the_worktree_then_names_its_card_and_opens_a_titled_terminal(self) -> None:
        self.running()
        self.reply("terminal create", 0, {"result": {"terminal": {"handle": "term_1", "surface": "visible"}}})
        self.plugin.launch(self.worktree, "agent-02-api", COMMAND)
        selector = f"path:{self.worktree}"
        shell = "agent --flag 'it'\"'\"'s \"$HOME\"'"
        self.assertEqual(
            self.calls(),
            [
                ["orca", "worktree", "show", "--worktree", selector, "--json"],
                [
                    "orca",
                    "worktree",
                    "set",
                    "--worktree",
                    selector,
                    "--parent-worktree",
                    "current",
                    "--display-name",
                    "agent-02-api",
                    "--workspace-status",
                    "in-progress",
                    "--json",
                ],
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
        self.assertEqual([c[1:3] for c in self.calls()], [["worktree", "show"], ["worktree", "show"], ["worktree", "set"], ["terminal", "create"]])

    def test_a_parent_orca_does_not_know_still_launches(self) -> None:
        self.running()
        self.reply("worktree set", 1)
        self.plugin.launch(self.worktree, "agent-02-api", COMMAND)
        self.assertEqual(self.calls()[-1][1:3], ["terminal", "create"])

    def test_a_worktree_orca_never_sees_names_the_repository_to_add(self) -> None:
        self.stub("orca")
        self.reply("worktree show", 1)
        with mock.patch("time.sleep"), self.assertRaisesRegex(BraidError, "orca repo add --path"):
            self.plugin.launch(self.worktree, "agent-02-api", COMMAND)
        self.assertNotIn("terminal", [call[1] for call in self.calls()])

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
