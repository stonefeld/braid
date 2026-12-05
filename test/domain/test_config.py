import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Optional
from unittest import mock

from braid.domain import config
from braid.errors import BraidError

ROOT = Path(__file__).resolve().parents[2]
BRAID = str(ROOT / "bin" / "braid")


def git(*args: str, cwd: Path) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, check=True, capture_output=True)


class Files(unittest.TestCase):
    def setUp(self) -> None:
        base = Path(tempfile.mkdtemp()).resolve()
        self.home, self.repo = base / "home", base / "repo"
        self.home.mkdir()
        self.repo.mkdir()
        git("init", "-q", cwd=self.repo)
        patch = mock.patch.dict(os.environ, {"HOME": str(self.home)})
        patch.start()
        self.addCleanup(patch.stop)

    def write(self, name: str, text: str) -> Path:
        path = self.home / ".config/braid/config.ini" if name == "home" else self.repo / ".braid" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def load(self, cwd: Optional[Path] = None) -> config.Config:
        return config.load(cwd or self.repo)

    def fails(self, pattern: str) -> None:
        with self.assertRaises(BraidError) as caught:
            self.load()
        self.assertRegex(str(caught.exception), pattern)


class Errors(Files):
    def test_a_team_key_in_a_person_file(self) -> None:
        self.write("local.ini", "agent = claude\nreview = required\n")
        self.fails(r"local\.ini:2: review is the team's")

    def test_a_person_key_in_the_team_file(self) -> None:
        self.write("config.ini", "schema = 1\n\n[design]\nmodel = opus\n")
        self.fails(r"config\.ini:4: design\.model is the person's")

    def test_an_unknown_key_names_the_closest(self) -> None:
        self.write("home", "[work]\nmodle = opus\n")
        self.fails(r"config\.ini:2: unknown key 'work\.modle' — did you mean 'work\.model'\?")

    def test_a_key_in_an_unknown_section(self) -> None:
        self.write("home", "[deploy]\nmodel = opus\n")
        self.fails(r"config\.ini:2: unknown key 'deploy\.model'")

    def test_a_value_outside_its_type(self) -> None:
        for name, line, shown in (
            ("config.ini", "schema = 1\nkeep_slices = maybe", r"config\.ini:2: keep_slices = maybe — expected yes or no"),
            ("config.ini", "schema = 1\naudit = sometimes", r"config\.ini:2: audit = sometimes — expected required or none"),
            ("local.ini", "max_workers = 0", r"local\.ini:1: max_workers = 0 — expected"),
            ("home", "max_workers = ²", r"config\.ini:1: max_workers = ² — expected"),
            ("home", "max_workers = four", r"config\.ini:1: max_workers = four — expected"),
            ("home", "[high]\nmodel =", r"config\.ini:2: high\.model =  — expected"),
            ("home", "launcher = my launcher", r"config\.ini:1: launcher = my launcher — expected"),
        ):
            with self.subTest(line):
                (self.repo / ".braid").mkdir(exist_ok=True)
                for leftover in (self.repo / ".braid").iterdir():
                    leftover.unlink()
                self.write("home", "")
                self.write(name, line + "\n")
                self.fails(shown)

    def test_a_profile_cannot_set_a_machine_key(self) -> None:
        for key in ("max_workers = 2", "launcher = tmux"):
            with self.subTest(key):
                self.write("local.ini", "profile = fast\n")
                self.write("profiles/fast.ini", f"agent = claude\n{key}\n")
                self.fails(r"fast\.ini:2: \w+ belongs to this machine")

    def test_a_profile_is_chosen_only_in_local_ini(self) -> None:
        self.write("home", "profile = fast\n")
        self.fails(r"config\.ini:1: profile is chosen in .*local\.ini")

    def test_a_profile_that_does_not_exist(self) -> None:
        self.write("local.ini", "\nprofile = fsat\n")
        self.fails(r"local\.ini:2: no profile 'fsat' — .*profiles/fsat\.ini")

    def test_a_missing_value_names_where_it_belongs(self) -> None:
        self.write("config.ini", "schema = 1\n")
        config = self.load()
        for key, section, shown in (
            ("review", "", r"review is not set — the team sets it in .*/repo/\.braid/config\.ini$"),
            ("model", "design", r"design\.model is not set — set it in .*/repo/\.braid/local\.ini or ~/\.config/braid/config\.ini$"),
        ):
            with self.subTest(key), self.assertRaises(BraidError) as caught:
                config.get(key, section)
            self.assertRegex(str(caught.exception), shown)

    def test_a_schema_other_than_braids(self) -> None:
        self.write("config.ini", "schema = 2\n")
        self.fails(r"config\.ini:1: schema = 2 — expected 1, braid's schema")

    def test_the_team_file_must_carry_a_schema(self) -> None:
        self.write("config.ini", "review = required\n")
        self.fails(r"config\.ini: schema is not set")

    def test_a_key_set_twice_in_one_file(self) -> None:
        self.write("home", "agent = claude\nagent = codex\n")
        self.fails(r"config\.ini:2: agent is already set on line 1")

    def test_a_line_that_is_not_a_setting(self) -> None:
        self.write("home", "agent claude\n")
        self.fails(r"config\.ini:1: expected 'key = value' or '\[section\]'")


class Resolution(Files):
    def test_a_trailing_comment_is_not_part_of_the_value(self) -> None:
        self.write("home", "agent = claude  # the one I pay for\n[work]\nmodel = gpt#5 ; cheap\n")
        config = self.load()
        self.assertEqual((config.get("agent"), config.get("model", "work")), ("claude", "gpt#5"))

    def test_an_indented_line_is_read(self) -> None:
        self.write("home", "[work]\n    model = opus\n")
        self.assertEqual(self.load().get("model", "work"), "opus")

    def test_person_keys_come_from_local_then_its_profile_then_home(self) -> None:
        self.write("home", "[work]\nmodel = home\neffort = home\nskill = home\n")
        self.write("profiles/team.ini", "[work]\nmodel = profile\neffort = profile\n")
        self.write("local.ini", "profile = team\n[work]\nmodel = local\n")
        config = self.load()
        self.assertEqual([config.get(k, "work") for k in ("model", "effort", "skill")], ["local", "profile", "home"])

    def test_a_top_level_agent_covers_the_seats_of_its_own_file(self) -> None:
        self.write("home", "agent = claude\n[review]\nagent = codex\n")
        self.write("local.ini", "[work]\nagent = cursor-agent\n")
        config = self.load()
        seats = ("design", "orchestrate", "work", "review", "audit")
        self.assertEqual([config.get("agent", s) for s in seats], ["claude", "claude", "cursor-agent", "codex", "claude"])
        self.write("local.ini", "agent = codex\n")
        self.assertEqual(self.load().get("agent", "review"), "codex")

    def test_local_max_workers_wins_either_way(self) -> None:
        self.write("home", "max_workers = 4\n")
        for local, expected in (("2", "2"), ("8", "8")):
            with self.subTest(local):
                self.write("local.ini", f"max_workers = {local}\n")
                self.assertEqual(self.load().get("max_workers"), expected)

    def test_a_worktree_reads_the_primary_checkouts_braid(self) -> None:
        self.write("config.ini", "schema = 1\nreview = required\n")
        git("commit", "-q", "--allow-empty", "-m", "first", cwd=self.repo)
        tree = self.repo.parent / "tree"
        git("worktree", "add", "-q", str(tree), cwd=self.repo)
        self.assertEqual(self.load(tree / ".").get("review"), "required")

    def test_outside_a_repository_only_the_person_file_is_read(self) -> None:
        self.write("home", "agent = claude\n")
        self.assertEqual(self.load(self.home).get("agent", "design"), "claude")

    def test_no_environment_variable_is_read(self) -> None:
        source = (ROOT / "braid" / "domain" / "config.py").read_text()
        self.assertNotRegex(source, r"environ(?!\[\"HOME\"\])|getenv|expandvars")


class Command(Files):
    def test_shows_every_winner_its_source_and_what_it_overrode(self) -> None:
        self.write("config.ini", "schema = 1\nsource = github\nkeep_slices = no\nreview = required\naudit = none\n[source]\nlaunchable_label = ready\n")
        self.write("home", "agent = claude\nmax_workers = 4\nlauncher = tmux\n[design]\nmodel = opus\n")
        self.write("profiles/fast.ini", "[design]\nmodel = sonnet\neffort = low\n")
        self.write("local.ini", "profile = fast\nmax_workers = 6\n[work]\nagent = codex\n")
        done = subprocess.run([BRAID, "config"], cwd=self.repo, capture_output=True, text=True, env={**os.environ, "HOME": str(self.home)})
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        rows = [line.split() for line in done.stdout.splitlines()]
        team, local, profile, home = ".braid/config.ini:", ".braid/local.ini:", ".braid/profiles/fast.ini:", "~/.config/braid/config.ini:"
        expected = [
            ("schema", "1", team + "1"),
            ("source", "github", team + "2"),
            ("source.launchable_label", "ready", team + "7"),
            ("keep_slices", "no", team + "3"),
            ("review", "required", team + "4"),
            ("audit", "none", team + "5"),
            ("agent", "claude", home + "1"),
            ("max_workers", "6", local + "2"),
            ("overrode", "4", home + "2"),
            ("launcher", "tmux", home + "3"),
            ("profile", "fast", local + "1"),
            ("design.agent", "claude", home + "1"),
            ("design.model", "sonnet", profile + "2"),
            ("overrode", "opus", home + "5"),
            ("design.effort", "low", profile + "3"),
            ("orchestrate.agent", "claude", home + "1"),
            ("work.agent", "codex", local + "4"),
            ("overrode", "claude", home + "1"),
            ("review.agent", "claude", home + "1"),
            ("audit.agent", "claude", home + "1"),
        ]
        self.assertEqual(len(rows), len(expected), done.stdout)
        for row, (key, value, where) in zip(rows, expected):
            with self.subTest(key):
                self.assertEqual(row[0], key)
                self.assertEqual(row[-2], value)
                self.assertTrue(row[-1].endswith(where), row[-1])

    def test_takes_no_arguments(self) -> None:
        done = subprocess.run([BRAID, "config", "list"], cwd=self.repo, capture_output=True, text=True)
        self.assertEqual((done.returncode, done.stderr), (1, "error: braid config takes no arguments\n"))
