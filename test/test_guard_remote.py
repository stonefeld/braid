import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / "plugins" / "builtin" / "agent" / "claude" / "hooks" / "guard_remote.py"

# Assembled at runtime so this file's own text cannot trip a guard reading it.
GH = "g" + "h"
PUSH = "pu" + "sh"

# (role, command, decision[, branch[, files]]); "allow" means the guard stays out of the way.
CASES: list[tuple[str, str, str, str, dict[str, str]]] = [
    # worker: no GitHub, no remote, in any spelling
    ("worker", f"{GH} issue view 1", "deny", "feat/x", {}),
    ("worker", f"{GH} pr list", "deny", "feat/x", {}),
    ("worker", f'bash -c "{GH} pr create"', "deny", "feat/x", {}),
    ("worker", f"sh -lc '{GH} pr create'", "deny", "feat/x", {}),
    ("worker", f'bash -lc "{GH} issue list"', "deny", "feat/x", {}),
    ("worker", f'eval "{GH} pr create"', "deny", "feat/x", {}),
    ("worker", f"cd /tmp && {GH} pr list", "deny", "feat/x", {}),
    ("worker", f"GH_TOKEN=x {GH} pr list", "deny", "feat/x", {}),
    ("worker", f"/opt/homebrew/bin/{GH} pr create", "deny", "feat/x", {}),
    ("worker", f"git {PUSH}", "deny", "feat/x", {}),
    ("worker", f"git {PUSH} origin HEAD", "deny", "feat/x", {}),
    ("worker", "git remote add upstream x", "deny", "feat/x", {}),
    # the role is the registration's, not the branch's: a custom branch prefix needs no environment
    ("worker", f"{GH} pr list", "deny", "bot/3-x", {}),
    # ... but reading and writing locally is the whole job
    ("worker", f"grep -rn {GH} docs/", "allow", "feat/x", {}),
    ("worker", "git fetch origin", "allow", "feat/x", {}),
    ("worker", "git commit -m 'fix(x): use the API'", "allow", "feat/x", {}),
    ("worker", f'git commit -m "revert: git {PUSH} to main"', "allow", "feat/x", {}),
    ("worker", f'git commit -m "do not git {PUSH} this"', "allow", "feat/x", {}),
    ("worker", "npm test", "allow", "feat/x", {}),
    # orchestrator: PRs ask, merges and closes are denied
    ("orchestrator", f"{GH} pr create --fill", "ask", "feat/x", {}),
    ("orchestrator", f"{GH} pr create --title x --body y", "ask", "feat/x", {}),
    ("orchestrator", f"{GH} pr merge 211", "deny", "feat/x", {}),
    ("orchestrator", f"{GH} pr close 211", "deny", "feat/x", {}),
    ("orchestrator", f"{GH} issue delete 211", "deny", "feat/x", {}),
    ("orchestrator", f"{GH} repo delete o/r", "deny", "feat/x", {}),
    ("orchestrator", f"{GH} issue view 211 --comments", "allow", "feat/x", {}),
    ("orchestrator", f"{GH} issue list --state open", "allow", "feat/x", {}),
    # orchestrator: the closing block has to actually close
    ("orchestrator", f"{GH} pr create --body 'Cierra #263'", "deny", "feat/x", {}),
    ("orchestrator", f"{GH} pr create --body 'Corrige #295 y #296'", "deny", "feat/x", {}),
    ("orchestrator", f"{GH} pr create --body 'Closes #1, #2'", "deny", "feat/x", {}),
    ("orchestrator", f"{GH} pr create --body 'Closes #1 and #2'", "deny", "feat/x", {}),
    ("orchestrator", f"{GH} pr create --body 'Closes: #1'", "deny", "feat/x", {}),
    ("orchestrator", f"{GH} pr create --body 'Closes #1\nCierra #2'", "deny", "feat/x", {}),
    ("orchestrator", f"{GH} pr create --body='Closes #1, #2'", "deny", "feat/x", {}),
    ("orchestrator", f"{GH} pr create --body-file pr.md", "deny", "feat/x", {"pr.md": "Cierra #263\n"}),
    ("orchestrator", f"{GH} pr create --body 'Closes #1'", "ask", "feat/x", {}),
    ("orchestrator", f"{GH} pr create --body 'Closes #1\nCloses #2\n\n## Why\n'", "ask", "feat/x", {}),
    ("orchestrator", f"{GH} pr create --body 'Fixes #1'", "ask", "feat/x", {}),
    ("orchestrator", f"{GH} pr create --body 'chore(deps): bump x'", "ask", "feat/x", {}),
    ("orchestrator", f"{GH} pr create --body-file pr.md", "ask", "feat/x", {"pr.md": "Closes #1\n"}),
    ("orchestrator", f"{GH} pr create --body-file missing.md", "ask", "feat/x", {}),
    ("orchestrator", f"{GH} pr create --body 'This does not fix #295 yet'", "ask", "feat/x", {}),
    ("orchestrator", f"{GH} pr create --body 'Follow-up to the PRD #182 (later batch)'", "ask", "feat/x", {}),
    ("orchestrator", f"{GH} pr create --body \"$(cat <<'EOF'\nCierra #263\nEOF\n)\"", "ask", "feat/x", {}),
    # orchestrator: gh api sends POST as soon as a field appears
    ("orchestrator", f"{GH} api -X DELETE repos/o/r", "deny", "feat/x", {}),
    ("orchestrator", f"{GH} api --method POST repos/o/r", "deny", "feat/x", {}),
    ("orchestrator", f"{GH} api --method=PATCH repos/o/r", "deny", "feat/x", {}),
    ("orchestrator", f"{GH} api repos/o/r/pulls/1/merge -f merge_method=squash", "deny", "feat/x", {}),
    ("orchestrator", f"{GH} api repos/o/r/issues/1/comments -F body=@note.md", "deny", "feat/x", {}),
    ("orchestrator", f"{GH} api graphql -f query=mutation_mergePullRequest", "deny", "feat/x", {}),
    ("orchestrator", f"{GH} api --field state=closed repos/o/r/issues/1", "deny", "feat/x", {}),
    ("orchestrator", f"{GH} api repos/o/r/pulls/1", "allow", "feat/x", {}),
    ("orchestrator", f"{GH} api -X GET search/issues -f q=braid", "allow", "feat/x", {}),
    # orchestrator: pushing the trunk, in the forms people actually use
    ("orchestrator", f"git {PUSH} origin master", "deny", "feat/x", {}),
    ("orchestrator", f"git {PUSH} -u origin main", "deny", "feat/x", {}),
    ("orchestrator", f"git {PUSH} --force origin main", "deny", "feat/x", {}),
    ("orchestrator", f"git {PUSH} origin HEAD:master", "deny", "feat/x", {}),
    ("orchestrator", f"git {PUSH} origin HEAD:main", "deny", "feat/x", {}),
    ("orchestrator", f"git {PUSH} origin +master", "deny", "feat/x", {}),
    ("orchestrator", f"git {PUSH} origin refs/heads/master", "deny", "feat/x", {}),
    ("orchestrator", f"git {PUSH} --delete origin master", "deny", "feat/x", {}),
    ("orchestrator", f"git {PUSH} --all origin", "deny", "feat/x", {}),
    ("orchestrator", f"git {PUSH} --mirror origin", "deny", "feat/x", {}),
    # bare push takes whatever is checked out
    ("orchestrator", f"git {PUSH}", "deny", "master", {}),
    ("orchestrator", f"git {PUSH} origin", "deny", "main", {}),
    ("orchestrator", f"git -C /somewhere {PUSH}", "deny", "master", {}),
    ("orchestrator", f"git checkout master && git {PUSH}", "deny", "master", {}),
    # unreadable branch and no refspec: the destination is unknowable, so fail closed
    ("orchestrator", f"git {PUSH}", "deny", "", {}),
    ("orchestrator", f"git {PUSH} origin feat/x", "allow", "", {}),
    # the feature branch is the whole point: it stays pushable
    ("orchestrator", f"git {PUSH}", "allow", "feat/x", {}),
    ("orchestrator", f"git {PUSH} origin feat/auth", "allow", "feat/x", {}),
    ("orchestrator", f"git {PUSH} -u origin feat/x", "allow", "feat/x", {}),
    ("orchestrator", f"git {PUSH} origin master:feat/x", "allow", "feat/x", {}),
    ("orchestrator", f"git {PUSH} origin feat/main-menu", "allow", "feat/main-menu", {}),
    ("orchestrator", f"git {PUSH} -o ci.skip origin feat/x", "allow", "feat/x", {}),
    # text that merely mentions a command is not a command
    ("orchestrator", f'echo "git {PUSH} origin master"', "allow", "feat/x", {}),
    ("orchestrator", f"git commit -m 'git {PUSH} origin master'", "allow", "feat/x", {}),
    ("orchestrator", f"grep -rn '{GH} pr merge' docs/", "allow", "feat/x", {}),
]


class GuardRemote(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.repos: dict[str, Path] = {}

    def repo_on(self, branch: str) -> Path:
        """A repository checked out on `branch`, or no repository at all for ""; the guard reads the branch off the disk."""
        if branch not in self.repos:
            path = self.tmp / f"repo{len(self.repos)}"
            path.mkdir()
            if branch:
                subprocess.run(["git", "init", "-q", "-b", branch], cwd=path, check=True)
                subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "x"], cwd=path, check=True)
            self.repos[branch] = path
        return self.repos[branch]

    def guard(self, payload: str, *argv: str) -> "subprocess.CompletedProcess[str]":
        env = {**os.environ, "PYTHONPATH": str(ROOT)}
        return subprocess.run([sys.executable, str(HOOK), *argv], input=payload, capture_output=True, text=True, env=env)

    def decide(self, role: str, command: str, branch: str = "feat/x", files: Optional[dict[str, str]] = None, protected: tuple[str, ...] = ()) -> str:
        cwd = self.repo_on(branch)
        for name, content in (files or {}).items():
            (cwd / name).write_text(content)
        done = self.guard(json.dumps({"tool_name": "Bash", "cwd": str(cwd), "tool_input": {"command": command}}), role, *protected)
        for name in files or {}:
            (cwd / name).unlink()

        # A crash is never read as "allow", which is what the old helper did.
        self.assertEqual((done.returncode, done.stderr), (0, ""), command)
        if not done.stdout.strip():
            return "allow"
        return json.loads(done.stdout)["hookSpecificOutput"]["permissionDecision"]

    def test_cases(self) -> None:
        for role, command, expected, branch, files in CASES:
            with self.subTest(role=role, command=command, branch=branch):
                self.assertEqual(self.decide(role, command, branch, files), expected)

    def test_protected_branches_come_from_the_registration(self) -> None:
        self.assertEqual(self.decide("orchestrator", f"git {PUSH} origin develop", protected=("develop",)), "deny")
        self.assertEqual(self.decide("orchestrator", f"git {PUSH} origin main", protected=("develop",)), "allow")
        self.assertEqual(self.decide("orchestrator", f"git {PUSH}", "develop", protected=("main", "develop")), "deny")

    def test_other_tools_and_empty_commands_are_left_alone(self) -> None:
        cwd = str(self.repo_on("feat/x"))
        for payload in ({"tool_name": "Read", "cwd": cwd}, {"tool_name": "Bash", "cwd": cwd, "tool_input": {"command": "  "}}):
            done = self.guard(json.dumps(payload), "worker")
            self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""))

    def test_a_guard_that_crashes_blocks_rather_than_allows(self) -> None:
        # Claude Code runs the tool after any exit but 2.
        done = self.guard(json.dumps({"tool_name": "Bash", "tool_input": ["not", "an", "object"]}), "worker")
        self.assertEqual(done.returncode, 2)
        self.assertIn("guard", done.stderr)

    def test_an_unknown_role_is_a_crash_not_a_pass(self) -> None:
        done = self.guard(json.dumps({"tool_name": "Bash", "tool_input": {"command": f"{GH} pr list"}}), "off")
        self.assertEqual(done.returncode, 2)


if __name__ == "__main__":
    unittest.main()
