import re
import tempfile
import unittest
from pathlib import Path

from braid.commands import COMMANDS
from braid.domain import seat

SKILLS = Path(__file__).resolve().parents[1] / "skills"
NAMES = ("braid-design", "braid-plan", "braid-orchestrate", "braid-review", "braid-audit", "braid-learn")
# shortcut: the commands later slices of the rewrite add (prd.md); delete each name here as it reaches COMMANDS.
COMING = frozenset(("init", "learn", "doctor", "status", "wave", "spawn", "wait", "gate", "land", "reap"))
# A command as the skills write one: `braid x` inline, or a line of a code block starting with it.
INLINE = re.compile(r"`braid ([a-z][a-z-]*)")
IN_BLOCK = re.compile(r"^braid ([a-z][a-z-]*)", re.MULTILINE)
BLOCK = re.compile(r"^```\w*\n(.*?)^```$", re.MULTILINE | re.DOTALL)
FRONT_MATTER = re.compile(r"---\nname: (.+)\ndescription: (.+)\n---\n")
FENCE = re.compile(r"^```\n(.*?)^```$", re.MULTILINE | re.DOTALL)


class TestSkills(unittest.TestCase):
    def test_braid_ships_one_folder_per_skill(self) -> None:
        self.assertEqual(sorted(path.name for path in SKILLS.iterdir()), sorted(NAMES))

    def test_each_skill_has_front_matter_naming_it(self) -> None:
        for name in NAMES:
            with self.subTest(name):
                found = FRONT_MATTER.match(_text(name))
                assert found, f"{name}: no front matter with name and description"
                self.assertEqual(found[1], name)
                self.assertLessEqual(len(found[2]), 1024)

    def test_each_skill_names_only_commands_braid_has(self) -> None:
        known = set(COMMANDS) | COMING
        for name in NAMES:
            with self.subTest(name):
                self.assertEqual(set(_named(_text(name))) - known, set())

    def test_the_finder_of_commands_sees_both_forms(self) -> None:
        self.assertEqual(_named("run `braid wave x`, `braid-plan`;\nbraid never guesses\n```bash\nbraid land 01\n```\n"), ["wave", "land"])

    def test_review_and_audit_show_the_verdict_land_parses(self) -> None:
        for name, file in (("braid-review", "review.md"), ("braid-audit", "audit.md")):
            with self.subTest(name):
                text = _text(name)
                self.assertIn(f".braid/run/{file}", text)
                examples = [block for block in FENCE.findall(text) if block.startswith("verdict:")]
                self.assertEqual(len(examples), 1, f"{name}: one example verdict in a plain code block")
                with tempfile.TemporaryDirectory() as folder:
                    path = Path(folder) / file
                    path.write_text(examples[0], encoding="utf-8")
                    self.assertIn(seat.verdict(path), ("land", "fix"))
                self.assertIn("verdict: land", text)
                self.assertIn("verdict: fix", text)


def _named(text: str) -> list[str]:
    return INLINE.findall(text) + [name for block in BLOCK.findall(text) for name in IN_BLOCK.findall(block)]


def _text(name: str) -> str:
    return (SKILLS / name / "SKILL.md").read_text(encoding="utf-8")
