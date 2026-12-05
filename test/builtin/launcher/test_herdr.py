from braid.errors import BraidError
from braid.plugins.contract import check
from test.builtin.launcher.stubbed import COMMAND, Stubbed, launcher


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
