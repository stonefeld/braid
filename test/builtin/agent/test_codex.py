import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Optional, cast
from unittest import mock

from braid.errors import BraidError
from braid.plugins.base import Agent, Model, Turn
from braid.plugins.contract import check
from braid.plugins.loader import BUILTIN, Found, load

ROOT = Path(__file__).resolve().parents[3]
CODEX = load(Found("agent", "codex", "braid", BUILTIN / "agent" / "codex"))
SPOKEN = "Implementá el alta — “usuarios” y contraseñas…\nsecond line, with a 'quote' and a $dollar"
CATALOG = {
    "fetched_at": "2026-12-01T00:00:00Z",
    "models": [
        {"slug": "gpt-6.2-sol", "visibility": "list", "upgrade": None, "supported_reasoning_levels": [{"effort": "low"}, {"effort": "ultra"}]},
        {"slug": "gpt-reserve", "visibility": "hide", "upgrade": None, "supported_reasoning_levels": [{"effort": "low"}]},
        {
            "slug": "gpt-5.6-sol",
            "visibility": "hide",
            "upgrade": {"model": "gpt-6.2-sol", "retirement_at": "2026-12-23T20:00:00Z"},
            "supported_reasoning_levels": [{"effort": "medium"}],
        },
    ],
}


def meta(cwd: Path, thread: str = "x", source: str = "user") -> dict[str, object]:
    return {"timestamp": "2026-09-29T18:29:51.300Z", "type": "session_meta", "payload": {"id": thread, "cwd": str(cwd), "thread_source": source}}


def event(kind: str, stamp: str) -> dict[str, object]:
    return {"timestamp": stamp, "type": "event_msg", "payload": {"type": kind, "turn_id": "t"}}


class Codex(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.codex_home = self.tmp / "home" / ".codex"
        self.codex_home.mkdir(parents=True)
        self.worktree = self.tmp / "worktrees" / "agent-01-login"
        self.worktree.mkdir(parents=True)
        self.count = 0
        patch = mock.patch.dict(os.environ, {"HOME": str(self.tmp / "home")})
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop("CODEX_HOME", None)
        self.agent = cast(Agent, CODEX())

    def session(self, records: list[dict[str, object]], day: str = "2026/09/29", moved: float = 0) -> Path:
        self.count += 1
        folder = self.codex_home / "sessions" / day
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"rollout-{self.count}.jsonl"
        path.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
        if moved:
            os.utime(path, (moved, moved))
        return path

    def turn(self, since: float = 0) -> Optional[tuple[int, str, int]]:
        found = self.agent.turn(self.worktree, since)
        return (int(found.moved), found.state, int(found.at)) if isinstance(found, Turn) else None


class Command(Codex):
    def test_the_seat_is_the_cli_that_can_ask_and_is_told_not_to_stop_for_approvals(self) -> None:
        seat = self.agent.command(self.worktree, "p", None, None)
        self.assertEqual(seat[:2], ["codex", "--sandbox"])
        self.assertIn("danger-full-access", seat)
        self.assertEqual(seat[seat.index("--ask-for-approval") + 1], "never")
        self.assertNotIn("--dangerously-bypass-approvals-and-sandbox", seat)
        self.assertNotIn("model_reasoning_effort", " ".join(seat))

    def test_a_detached_worker_gets_exec_without_the_flag_exec_rejects(self) -> None:
        headless = self.agent.headless_command(self.worktree, "p", None, None)
        self.assertEqual(headless[:2], ["codex", "exec"])
        self.assertIn("danger-full-access", headless)
        self.assertNotIn("--ask-for-approval", headless)

    def test_a_headless_seat_that_is_not_the_worker_leaves_no_session_to_take_for_it(self) -> None:
        self.assertIn("--ephemeral", self.agent.headless_command(None, "p", None, None))
        self.assertNotIn("--ephemeral", self.agent.headless_command(self.worktree, "p", None, None))

    def test_a_configured_model_and_effort_reach_both_halves(self) -> None:
        for build in (self.agent.command, self.agent.headless_command):
            line = build(self.worktree, "p", "gpt-6.2-sol", "high")
            self.assertEqual(line[line.index("--model") + 1], "gpt-6.2-sol")
            self.assertEqual(line[line.index("-c") + 1], "model_reasoning_effort=high")

    def test_the_prompt_arrives_byte_for_byte(self) -> None:
        stub = self.tmp / "codex"
        stub.write_text('#!/bin/sh\nfor last; do :; done\nprintf \'%s\' "$last" >"$SAID"\n')
        stub.chmod(0o755)
        for build in (self.agent.command, self.agent.headless_command):
            said = self.tmp / "said"
            line = build(self.worktree, SPOKEN, None, None)
            env = {**os.environ, "SAID": str(said), "LC_ALL": "C"}
            subprocess.run([str(stub), *line[1:]], check=True, env=env)
            self.assertEqual(said.read_bytes(), SPOKEN.encode())

    def test_a_skill_is_invoked_with_a_dollar_and_the_contract_goes_in_the_prompt(self) -> None:
        self.assertEqual(self.agent.skill_prefix, "$")
        self.assertFalse(self.agent.injects_contract)


class Catalog(Codex):
    def test_visible_models_their_efforts_and_the_retiring_ones_upgrade(self) -> None:
        (self.codex_home / "models_cache.json").write_text(json.dumps(CATALOG))
        self.assertEqual(
            self.agent.models(),
            [Model("gpt-6.2-sol", ("low", "ultra")), Model("gpt-5.6-sol", ("medium",), "gpt-6.2-sol", "2026-12-23")],
        )
        self.assertEqual(self.agent.efforts(), ["low", "ultra", "medium"])

    def test_a_missing_or_unreadable_cache_is_unknown_never_an_error(self) -> None:
        self.assertIsNone(self.agent.models())
        self.assertIn("high", self.agent.efforts())
        for broken in ("{not json", "[]", '{"models": {}}'):
            (self.codex_home / "models_cache.json").write_text(broken)
            self.assertIsNone(self.agent.models(), broken)

    def test_codex_home_is_where_it_reads(self) -> None:
        elsewhere = self.tmp / "elsewhere"
        elsewhere.mkdir()
        (elsewhere / "models_cache.json").write_text(json.dumps(CATALOG))
        with mock.patch.dict(os.environ, {"CODEX_HOME": str(elsewhere)}):
            self.assertEqual(len(self.agent.models() or []), 2)

    def test_it_keeps_its_contract_with_the_cache_present_and_absent(self) -> None:
        self.assertEqual(check("agent", CODEX), [])
        (self.codex_home / "models_cache.json").write_text(json.dumps(CATALOG))
        self.assertEqual(check("agent", CODEX), [])

    def test_braid_plugin_test_is_green_with_the_cache_present_and_absent(self) -> None:
        for present in (False, True):
            if present:
                (self.codex_home / "models_cache.json").write_text(json.dumps(CATALOG))
            done = subprocess.run([str(ROOT / "bin" / "braid"), "plugin", "test", "agent", "codex"], cwd=self.tmp, capture_output=True, text=True)
            self.assertEqual((done.returncode, done.stderr), (0, ""), done.stdout)
            self.assertIn("keeps its contract", done.stdout)


class Turns(Codex):
    def test_nothing_without_a_session(self) -> None:
        self.assertIsNone(self.turn())

    def test_a_started_turn_is_running(self) -> None:
        self.session([meta(self.worktree), event("task_started", "2026-09-29T18:29:51.336Z")])
        self.assertEqual(self.turn(), (1790706591, "running", 1790706591))

    def test_a_completed_or_interrupted_turn_has_ended(self) -> None:
        for ending in ("task_complete", "turn_aborted"):
            shutil.rmtree(self.codex_home / "sessions", ignore_errors=True)
            self.session([meta(self.worktree), event("task_started", "2026-09-29T18:29:51.336Z"), event(ending, "2026-09-29T18:47:59.779Z")])
            self.assertEqual(self.turn(), (1790707679, "ended", 1790707679), ending)

    def test_a_correction_is_a_new_turn(self) -> None:
        self.session(
            [
                meta(self.worktree),
                event("task_started", "2026-09-29T18:29:51.336Z"),
                event("task_complete", "2026-09-29T18:47:59.779Z"),
                event("task_started", "2026-09-29T23:43:40.393Z"),
            ]
        )
        self.assertEqual(self.turn(), (1790725420, "running", 1790725420))

    def test_another_worktree_is_not_this_one(self) -> None:
        self.session([meta(Path(f"{self.worktree}-other")), event("task_started", "2026-09-29T18:29:51.336Z")])
        self.assertIsNone(self.turn())

    def test_a_subagent_moves_the_worker_but_is_not_its_turn(self) -> None:
        self.session([meta(self.worktree), event("task_started", "2026-09-29T18:29:51.336Z")], moved=1_790_706_600)
        self.session(
            [meta(self.worktree, source="subagent"), event("task_started", "2026-09-29T18:30:00.000Z"), event("task_complete", "2026-09-29T18:31:00.000Z")],
            moved=1_790_706_700,
        )
        self.assertEqual(self.turn(), (1790706660, "running", 1790706591))

    def test_opening_a_finished_session_is_not_the_worker_moving(self) -> None:
        settings: dict[str, object] = {"timestamp": "2026-11-24T15:23:00.000Z", "type": "event_msg", "payload": {"type": "thread_settings_applied"}}
        self.session(
            [meta(self.worktree), event("task_started", "2026-09-29T18:29:51.336Z"), event("task_complete", "2026-09-29T18:47:59.779Z"), settings],
            moved=1_795_000_000,
        )
        self.assertEqual(self.turn(), (1790707679, "ended", 1790707679))

    def test_only_a_subagent_is_still_not_a_turn(self) -> None:
        self.session([meta(self.worktree, source="subagent"), event("task_complete", "2026-09-29T18:31:00.000Z")])
        self.assertEqual(self.turn(), (1790706660, "unknown", 0))

    def test_a_session_older_than_the_worker_is_a_previous_worker(self) -> None:
        self.session([meta(self.worktree), event("task_complete", "2026-09-29T18:47:59.779Z")], moved=1_000)
        self.assertIsNone(self.turn(since=2000))

    def test_the_newest_of_several_sessions_answers(self) -> None:
        self.session([meta(self.worktree), event("task_complete", "2026-09-29T18:47:59.779Z")], moved=1_790_706_600)
        self.session([meta(self.worktree), event("task_started", "2026-09-29T20:00:00.000Z")], day="2026/09/30", moved=1_790_706_900)
        found = self.turn()
        self.assertEqual(found and found[1], "running")

    def test_an_event_it_does_not_know_is_a_turn_it_does_not_know(self) -> None:
        self.session([meta(self.worktree), event("something_new", "2026-09-29T18:29:51.336Z")])
        found = self.turn()
        self.assertEqual(found and found[1], "unknown")

    def test_a_malformed_line_does_not_stop_the_read(self) -> None:
        path = self.session([meta(self.worktree), event("task_started", "2026-09-29T18:29:51.336Z")])
        with path.open("a", encoding="utf-8") as handle:
            handle.write('{"type": "event_msg", not json\n')
            handle.write(json.dumps(event("task_complete", "2026-09-29T18:47:59.779Z")) + "\n")
        found = self.turn()
        self.assertEqual(found and found[1], "ended")

    def test_a_timestamp_it_cannot_read_falls_back_to_the_file(self) -> None:
        self.session([meta(self.worktree), event("task_complete", "yesterday")], moved=1_790_000_000)
        found = self.turn()
        self.assertEqual(found and found[2], 1790000000)

    def test_a_worktree_reached_through_a_link_is_the_same_worker(self) -> None:
        link = self.tmp / "link"
        link.symlink_to(self.worktree)
        self.session([meta(link), event("task_started", "2026-09-29T18:29:51.336Z")])
        found = self.turn()
        self.assertEqual(found and found[1], "running")


class Archive(Codex):
    def test_a_reaped_workers_sessions_are_archived_its_subagents_too_and_nobody_elses(self) -> None:
        stub = self.tmp / "bin" / "codex"
        stub.parent.mkdir()
        stub.write_text('#!/bin/sh\n[ "$1" = archive ] && printf \'%s\\n\' "$2" >>"$ARCHIVED"\nexit 0\n')
        stub.chmod(0o755)
        self.session([meta(self.worktree, "w-1")])
        self.session([meta(self.worktree, "w-2", "subagent")])
        self.session([meta(self.tmp / "other", "x-1")])
        archived = self.tmp / "archived"
        with mock.patch.dict(os.environ, {"PATH": f"{stub.parent}:{os.environ['PATH']}", "ARCHIVED": str(archived)}):
            self.agent.archive(self.worktree, 0)
        self.assertEqual(sorted(archived.read_text().split()), ["w-1", "w-2"])

    def test_a_session_codex_would_not_archive_is_named(self) -> None:
        stub = self.tmp / "bin" / "codex"
        stub.parent.mkdir()
        stub.write_text("#!/bin/sh\nexit 1\n")
        stub.chmod(0o755)
        self.session([meta(self.worktree, "w-1")])
        with mock.patch.dict(os.environ, {"PATH": f"{stub.parent}:{os.environ['PATH']}"}):
            with self.assertRaisesRegex(BraidError, "w-1"):
                self.agent.archive(self.worktree, 0)


class Probe(Codex):
    def setUp(self) -> None:
        super().setUp()
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        self.config = self.codex_home / "config.toml"

    def trust(self, path: Path, level: str = "trusted") -> None:
        with self.config.open("a") as handle:
            handle.write(f'[projects."{path}"]\ntrust_level = "{level}"\n')

    def test_no_config_at_all_is_no_trust(self) -> None:
        line = self.agent.checkout_probe(self.repo)
        self.assertIn("open codex once in", line or "")

    def test_an_untrusted_repository_is_named_and_a_trusted_one_passes_by_its_real_path(self) -> None:
        self.trust(Path("/elsewhere"))
        self.assertIn("open codex once in", self.agent.checkout_probe(self.repo) or "")
        self.trust(self.repo)
        link = self.tmp / "linked"
        link.symlink_to(self.repo)
        self.assertIsNone(self.agent.checkout_probe(link))

    def test_a_repository_marked_untrusted_is_not_trusted(self) -> None:
        self.trust(self.repo, "untrusted")
        self.assertIsNotNone(self.agent.checkout_probe(self.repo))

    def test_an_agents_md_past_the_limit_is_named_unless_the_limit_was_raised(self) -> None:
        self.trust(self.repo)
        (self.repo / "AGENTS.md").write_text("rule " * 8000)
        self.assertIn("every worker gets it cut", self.agent.checkout_probe(self.repo) or "")
        self.config.write_text("project_doc_max_bytes = 65536\n" + self.config.read_text())
        self.assertIsNone(self.agent.checkout_probe(self.repo))


if __name__ == "__main__":
    unittest.main()
