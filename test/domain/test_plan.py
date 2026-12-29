import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Optional

from braid.domain.plan import document, lines, waves
from braid.domain.slice import Slice
from braid.errors import BraidError

ROOT = Path(__file__).resolve().parents[2]

# A stub tracker: issues live as <state>/<n>.json, {"title", "body", "children", "labels"}.
FAKE_GH = """#!/usr/bin/env python3
import json, os, sys
from pathlib import Path

args, state = sys.argv[1:], Path(os.environ["GH_STATE"])
if args[:1] == ["auth"]:
    sys.exit(0)
if args[:2] not in (["issue", "view"], ["issue", "edit"]) or not (state / (args[2] + ".json")).is_file():
    sys.exit(1)
path = state / (args[2] + ".json")
issue = json.loads(path.read_text())
if args[1] == "edit":
    issue["body"] = Path(args[args.index("--body-file") + 1]).read_text()
    path.write_text(json.dumps(issue))
    sys.exit(0)
fields = args[args.index("--json") + 1]
if fields == "subIssues":
    nodes = [{"number": n, "state": "CLOSED" if n in issue.get("closed", []) else "OPEN"} for n in issue["children"]]
    print(json.dumps({"subIssues": {"nodes": nodes}}))
elif fields == "labels":
    print(json.dumps({"labels": [{"name": n} for n in issue.get("labels", [])]}))
else:
    print(json.dumps({"number": int(args[2]), "title": issue["title"], "body": issue["body"], "url": "https://x/" + args[2]}))
"""


def s(slice_id: str, *blocked_by: str, setup: bool = False) -> Slice:
    return Slice(slice_id, "standard", setup, blocked_by)


def slice_text(title: str, blocked_by: str = "", setup: str = "no", prose: str = "Build it.") -> str:
    return f"# {title}\n\n```braid\ncomplexity: standard\nsetup: {setup}\nblocked-by: {blocked_by}\n```\n\n## What to build\n\n{prose}\n"


class Waves(unittest.TestCase):
    def test_independent_slices_share_a_wave(self) -> None:
        self.assertEqual(waves([s("a"), s("b")]), [["a", "b"]])

    def test_a_blocker_pushes_to_the_next_wave(self) -> None:
        self.assertEqual(waves([s("a"), s("b", "a")]), [["a"], ["b"]])

    def test_a_slice_waits_for_its_deepest_blocker_not_its_first(self) -> None:
        self.assertEqual(waves([s("a"), s("b", "a"), s("c", "a", "b")]), [["a"], ["b"], ["c"]])

    def test_two_setup_slices_never_share_a_wave(self) -> None:
        self.assertEqual(waves([s("a", setup=True), s("b", setup=True)]), [["a"], ["b"]])

    def test_one_setup_slice_may_share_with_ordinary_ones(self) -> None:
        self.assertEqual(waves([s("a", setup=True), s("b"), s("c")]), [["a", "b", "c"]])

    def test_declaration_order_is_stable(self) -> None:
        self.assertEqual(waves([s("z"), s("m"), s("a")]), [["z", "m", "a"]])

    def test_an_unknown_blocker_is_an_error(self) -> None:
        with self.assertRaisesRegex(BraidError, "a is blocked by '412', which is not a slice of this feature"):
            waves([s("a", "412")])

    def test_a_cycle_is_an_error_naming_it(self) -> None:
        with self.assertRaisesRegex(BraidError, "a -> b -> a"):
            waves([s("a", "b"), s("b", "a")])

    def test_lines(self) -> None:
        self.assertEqual(lines([["a", "b"], ["c"]]), ["wave 1: a, b", "wave 2: c"])


class Document(unittest.TestCase):
    def test_a_new_plan_has_a_title_the_waves_and_room_for_people(self) -> None:
        text = document("", "auth", [["a"]])
        self.assertTrue(text.startswith("# Plan — auth\n\n```braid\nwave 1: a\n```\n"))
        self.assertIn("## Contracts", text)

    def test_only_the_fence_is_rewritten(self) -> None:
        text = document("", "auth", [["a"]]).replace("<Only what spans", "The token shape is shared. <")
        again = document(text, "auth", [["a", "b"]])
        self.assertIn("wave 1: a, b", again)
        self.assertIn("The token shape is shared.", again)
        self.assertEqual((again.count("```braid"), again.count("## Contracts")), (1, 1))

    def test_a_document_without_a_fence_keeps_its_text_and_gets_one_appended(self) -> None:
        text = document("The PRD, written by a person.", "100", [["101"]])
        self.assertTrue(text.startswith("The PRD, written by a person.\n\n```braid\nwave 1: 101\n```"))

    def test_a_crlf_document_gets_its_fence_rewritten_not_a_second_one(self) -> None:
        edited = document("The PRD.", "100", [["101"]]).replace("\n", "\r\n")
        again = document(edited, "100", [["101", "102"]])
        self.assertEqual(again.count("```braid"), 1)
        self.assertIn("wave 1: 101, 102", again)


class Command(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        self.source("files", "[source]", "folder = docs/specs")
        self.feature = self.repo / "docs" / "specs" / "auth"
        self.feature.mkdir(parents=True)
        self.gh_state = self.tmp / "gh"
        self.gh_state.mkdir()
        self.bin = self.tmp / "bin"
        self.bin.mkdir()

    def git(self, *args: str) -> None:
        subprocess.run(["git", *args], cwd=self.repo, check=True, capture_output=True)

    def source(self, name: str, *more: str) -> None:
        (self.repo / ".braid").mkdir(exist_ok=True)
        (self.repo / ".braid" / "config.ini").write_text("\n".join(["schema = 1", f"source = {name}", *more]) + "\n")

    def braid(self, *args: str, path: Optional[str] = None) -> subprocess.CompletedProcess[str]:
        env = {**os.environ, "GH_STATE": str(self.gh_state), "PATH": path or f"{self.bin}:{os.environ['PATH']}"}
        return subprocess.run([str(ROOT / "bin" / "braid"), "plan", *args], cwd=self.repo, capture_output=True, text=True, env=env)

    def ok(self, *args: str) -> str:
        done = self.braid(*args)
        self.assertEqual((done.returncode, done.stderr), (0, ""), done.stdout)
        return done.stdout

    def failed(self, *args: str, path: Optional[str] = None) -> str:
        done = self.braid(*args, path=path)
        self.assertEqual((done.returncode, done.stderr.count("\n")), (1, 1), done.stderr)
        return done.stderr

    def gh(self, body: str = "") -> None:
        (self.bin / "gh").write_text(body or FAKE_GH)
        (self.bin / "gh").chmod(0o755)

    def issue(self, number: int, title: str, body: str, children: tuple[int, ...] = (), **more: object) -> None:
        issue = {"title": title, "body": body, "children": list(children), **more}
        (self.gh_state / f"{number}.json").write_text(json.dumps(issue))

    def body(self, number: int) -> str:
        return json.loads((self.gh_state / f"{number}.json").read_text())["body"]

    def test_slices_in_files(self) -> None:
        (self.feature / "01-login.md").write_text(slice_text("01-login", prose="This slice needs setup: yes is a sentence, not a field."))
        (self.feature / "02-session.md").write_text(slice_text("02-session"))
        (self.feature / "03-audit.md").write_text(slice_text("03-audit"))
        (self.feature / "04-e2e.md").write_text(slice_text("04-e2e", "01-login", "yes"))
        (self.feature / "prd.md").write_text("The design.\n")

        self.assertEqual(self.ok("auth", "--check"), "wave 1: 01-login, 02-session, 03-audit\nwave 2: 04-e2e\n")
        self.assertFalse((self.feature / "plan.md").exists())

        self.assertIn(f"wrote the plan to {self.feature / 'plan.md'}", self.ok("auth"))
        plan = (self.feature / "plan.md").read_text()
        self.assertIn("```braid\nwave 1: 01-login, 02-session, 03-audit\nwave 2: 04-e2e\n```", plan)
        self.assertIn("## Contracts", plan)

    def test_an_id_that_is_not_its_own_slug(self) -> None:
        (self.feature / "42-with-a-long-title.md").write_text(slice_text("An id that is not a filename"))
        self.assertEqual(self.ok("auth", "--check"), "wave 1: 42-with-a-long-title\n")

    def test_an_unusable_slice_fails_the_check_naming_it(self) -> None:
        (self.feature / "01-login.md").write_text(slice_text("01-login").replace("setup:", "setups:"))
        self.assertIn("01-login: unknown key 'setups'", self.failed("auth", "--check"))
        (self.feature / "01-login.md").write_text(slice_text("01-login", "99-missing"))
        self.assertIn("'99-missing', which is not a slice", self.failed("auth", "--check"))

    def test_a_feature_that_is_not_a_folder_or_is_empty(self) -> None:
        self.assertIn(str(self.repo / "docs" / "specs" / "nope"), self.failed("nope"))
        self.assertIn("no slices", self.failed("auth"))

    # ADR 0005: the folder is the team's to name, and braid assumes none.
    def test_the_files_source_reads_the_folder_the_team_names(self) -> None:
        self.source("files", "[source]", "folder = specs")
        (self.repo / "specs" / "auth").mkdir(parents=True)
        (self.repo / "specs" / "auth" / "01-login.md").write_text(slice_text("01-login"))
        self.assertEqual(self.ok("auth", "--check"), "wave 1: 01-login\n")

        self.source("files")
        self.assertIn("source.folder is not set — the team sets it in", self.failed("auth"))

    def test_arguments(self) -> None:
        self.assertIn("usage: braid plan <feature> [--check]", self.failed())
        self.assertIn("usage", self.failed("auth", "--dry-run"))
        (self.repo / ".braid" / "config.ini").write_text("schema = 1\n")
        self.assertIn("source is not set", self.failed("auth"))

    def test_slices_in_a_tracker(self) -> None:
        self.source("github")
        self.gh()
        self.issue(100, "Payments", "The PRD, written by a person. This paragraph is the point of the issue.", (101, 102, 103), closed=[103])
        self.issue(101, "Take a payment", slice_text("Take a payment"))
        self.issue(102, "Refund a payment", slice_text("Refund a payment", "101"))
        self.issue(103, "Shipped long ago", "no block at all")

        self.assertEqual(self.ok("100", "--check"), "wave 1: 101\nwave 2: 102\n")
        self.assertIn("wrote the plan to #100", self.ok("100"))
        body = self.body(100)
        self.assertIn("```braid\nwave 1: 101\nwave 2: 102\n```", body)
        self.assertIn("written by a person", body)
        self.assertIn("## Contracts", body)
        self.assertFalse((self.repo / "docs" / "specs" / "100").exists())

        # Edited in GitHub's web UI, which saves CRLF.
        self.issue(100, "Payments", body.replace("<Only what spans", "The token shape is shared. <").replace("\n", "\r\n"), (101, 102))
        self.ok("100")
        body = self.body(100)
        self.assertIn("The token shape is shared.", body)
        self.assertEqual((body.count("```braid"), body.count("## Contracts")), (1, 1))

    def test_a_tracker_slice_is_read_with_its_title(self) -> None:
        self.source("github")
        self.gh()
        self.issue(100, "Payments", "", (101,))
        self.issue(101, "Take a payment", "no block")
        self.assertIn("101: no ```braid block", self.failed("100"))

    def test_launchable_label_withdraws_the_rest(self) -> None:
        self.source("github", "[source]", "launchable_label = ready")
        self.gh()
        self.issue(100, "Payments", "", (101, 102))
        self.issue(101, "Take a payment", slice_text("Take a payment"), labels=["ready"])
        self.issue(102, "A spike", "not a slice", labels=["spike"])
        self.assertEqual(self.ok("100", "--check"), "open sub-issues of #100 that are not slices, without the label 'ready': #102\nwave 1: 101\n")

    def test_a_tracker_feature_is_its_parent_issue(self) -> None:
        self.source("github")
        self.gh()
        self.assertIn("parent issue's number", self.failed("payments"))

    def test_when_the_tracker_does_not_answer(self) -> None:
        self.source("github")
        self.gh("#!/bin/sh\nexit 1\n")
        message = self.failed("100")
        self.assertIn("gh auth login", message)

        self.gh('#!/bin/sh\ncase "$1" in auth) exit 0 ;; *) exit 1 ;; esac\n')
        message = self.failed("100")
        self.assertIn("about the issue itself", message)
        self.assertNotIn("gh auth login", message)
        self.assertNotIn("no slices", message)

        bare = self.tmp / "bare"
        bare.mkdir()
        (bare / "git").symlink_to(shutil.which("git") or "git")
        (bare / "python3").symlink_to(sys.executable)
        self.assertIn("gh CLI is not installed", self.failed("100", path=str(bare)))


if __name__ == "__main__":
    unittest.main()
