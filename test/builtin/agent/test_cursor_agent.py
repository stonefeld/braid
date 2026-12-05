import unittest
from pathlib import Path
from unittest import mock

from braid.plugins.base import Agent
from braid.plugins.contract import check
from braid.plugins.loader import Found, load

ROOT = Path(__file__).resolve().parents[3]
PROMPT = "do the thing"


def cursor() -> type:
    folder = ROOT / "plugins" / "builtin" / "agent" / "cursor-agent"
    return load(Found("agent", "cursor-agent", "braid", folder))


class CursorAgent(unittest.TestCase):
    def setUp(self) -> None:
        self.plugin = cursor()()
        self.worktree = Path("/unused")

    def test_keeps_the_agent_contract(self) -> None:
        self.assertEqual(check("agent", cursor()), [])

    def test_interactive_runs_the_cli_unattended_on_the_prompt(self) -> None:
        self.assertEqual(self.plugin.command(self.worktree, PROMPT, None, None), ["cursor-agent", "--force", PROMPT])

    def test_interactive_passes_a_configured_model(self) -> None:
        self.assertEqual(self.plugin.command(self.worktree, PROMPT, "m", None), ["cursor-agent", "--force", "--model", "m", PROMPT])

    def test_headless_is_print_mode_with_the_trust_only_it_accepts(self) -> None:
        self.assertEqual(self.plugin.headless_command(self.worktree, PROMPT, "m", None), ["cursor-agent", "-p", "--force", "--trust", "--model", "m", PROMPT])

    def test_skills_are_invoked_with_a_slash(self) -> None:
        self.assertEqual((self.plugin.skill_prefix, self.plugin.injects_contract), ("/", False))

    def test_available_is_whether_the_cli_is_on_path(self) -> None:
        with mock.patch("shutil.which", return_value="/bin/cursor-agent") as which:
            self.assertTrue(self.plugin.available())
        which.assert_called_once_with("cursor-agent")
        with mock.patch("shutil.which", return_value=None):
            self.assertFalse(self.plugin.available())

    def test_names_no_models_and_no_efforts(self) -> None:
        self.assertIsInstance(self.plugin, Agent)
        with self.assertRaises(NotImplementedError):
            self.plugin.models()
        with self.assertRaises(NotImplementedError):
            self.plugin.efforts()


if __name__ == "__main__":
    unittest.main()
