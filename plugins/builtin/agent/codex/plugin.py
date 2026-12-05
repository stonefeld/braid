import json
import os
import re
import shutil
from pathlib import Path
from typing import Optional, cast

from braid.errors import BraidError
from braid.plugins.base import Agent, Model, Turn
from braid.run import run

from . import sessions

api = 1
# The worktree is the confinement; workspace-write would only take the network away.
ACCESS = ["--sandbox", "danger-full-access"]
# What Codex documents for model_reasoning_effort, for when its own catalog cannot be read.
DOCUMENTED_EFFORTS = ["minimal", "low", "medium", "high", "xhigh"]
# Codex's own default for project_doc_max_bytes.
DOC_LIMIT = 32768
SETTING = re.compile(r"\s*(\w+)\s*=\s*(.*?)\s*$")


class Codex(Agent):
    skill_prefix = "$"

    def available(self) -> bool:
        return shutil.which("codex") is not None

    def command(self, worktree: Optional[Path], prompt: str, model: Optional[str], effort: Optional[str]) -> list[str]:
        # The TUI, which can ask a question; told never to stop for an approval nobody is there to give.
        return ["codex", *ACCESS, "--ask-for-approval", "never", *_chosen(model, effort), prompt]

    def headless_command(self, worktree: Optional[Path], prompt: str, model: Optional[str], effort: Optional[str]) -> list[str]:
        # exec has nobody to ask, and rejects --ask-for-approval outright.
        # A seat's session in the worker's worktree would read as the worker's turn.
        unrecorded = ["--ephemeral"] if worktree is None else []
        return ["codex", "exec", *unrecorded, *ACCESS, *_chosen(model, effort), prompt]

    def models(self) -> Optional[list[Model]]:
        entries = _catalog()
        if entries is None:
            return None

        found: list[Model] = []
        for entry in entries:
            slug, upgrade = entry.get("slug"), _object(entry.get("upgrade"))
            # A hidden model being retired is still served, so a person who configured it hears of its replacement.
            if not isinstance(slug, str) or (entry.get("visibility") != "list" and not upgrade):
                continue
            replaced_by, retires = upgrade.get("model"), upgrade.get("retirement_at")
            found.append(
                Model(
                    slug,
                    tuple(_efforts(entry)),
                    replaced_by if isinstance(replaced_by, str) else None,
                    retires[:10] if isinstance(retires, str) else None,
                )
            )
        return found

    def efforts(self) -> list[str]:
        entries = _catalog()
        if entries is None:
            return DOCUMENTED_EFFORTS

        accepted: list[str] = []
        for entry in entries:
            accepted += [e for e in _efforts(entry) if e not in accepted]
        return accepted

    def turn(self, worktree: Path, since: float) -> Optional[Turn]:
        found = sessions.of(_home() / "sessions", worktree, since)
        if not found:
            return None

        own = [s for s in found if s.own]
        newest = max(own, key=lambda s: s.moved) if own else None
        state, at = sessions.latest_turn(newest.path, newest.moved) if newest else ("unknown", 0.0)
        return Turn(max(s.moved for s in found), state, at)

    def archive(self, worktree: Path, since: float) -> None:
        # Archived, never deleted: `codex unarchive <id>` brings one back.
        failed: list[str] = []
        for session in sessions.of(_home() / "sessions", worktree, since):
            if not session.id:
                continue
            try:
                run("codex", "archive", session.id)
            except BraidError:
                failed.append(session.id)
        if failed:
            raise BraidError(f"could not archive codex sessions {', '.join(failed)}")

    def checkout_probe(self, checkout: Path) -> Optional[str]:
        config = _home() / "config.toml"
        try:
            lines = config.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            lines = []

        # No flag skips the folder-trust prompt, and braid does not answer it on a person's behalf.
        if not any(_trusted(lines, str(path)) for path in (checkout, checkout.resolve())):
            return (
                f"codex has not been asked to trust this repository — open codex once in {checkout} and accept its folder prompt, or every worker waits at it"
            )

        doc = checkout / "AGENTS.override.md"
        doc = doc if doc.is_file() else checkout / "AGENTS.md"
        limit = _doc_limit(lines)
        size = doc.stat().st_size if doc.is_file() else 0
        if size > limit:
            cut = f"codex reads only the first {limit} bytes of {doc.name}, which has {size} — every worker gets it cut"
            return f"{cut}. shorten it, or raise project_doc_max_bytes in {config} on every machine"
        return None


def _chosen(model: Optional[str], effort: Optional[str]) -> list[str]:
    return [*(["--model", model] if model else []), *(["-c", f"model_reasoning_effort={effort}"] if effort else [])]


def _home() -> Path:
    return Path(os.environ.get("CODEX_HOME") or Path(os.environ["HOME"]) / ".codex")


def _catalog() -> Optional[list[dict[str, object]]]:
    """The models in Codex's own cache of its catalog; None when it cannot be read."""
    try:
        catalog = _object(cast(object, json.loads((_home() / "models_cache.json").read_text(encoding="utf-8"))))
    except (OSError, ValueError):
        return None

    entries = catalog.get("models")
    if not isinstance(entries, list):
        return None
    return [_object(e) for e in cast("list[object]", entries)]


def _efforts(entry: dict[str, object]) -> list[str]:
    levels = entry.get("supported_reasoning_levels")
    named = [_object(level).get("effort") for level in cast("list[object]", levels)] if isinstance(levels, list) else []
    return [e for e in named if isinstance(e, str)]


def _trusted(lines: list[str], path: str) -> bool:
    inside = False
    for line in lines:
        if line.startswith("["):
            inside = line.strip() == f'[projects."{path}"]'
        elif inside and _setting(line) == ("trust_level", '"trusted"'):
            return True
    return False


def _doc_limit(lines: list[str]) -> int:
    for line in lines:
        if line.startswith("["):
            break
        setting = _setting(line)
        if setting and setting[0] == "project_doc_max_bytes" and setting[1].isdigit():
            return int(setting[1])
    return DOC_LIMIT


def _setting(line: str) -> Optional[tuple[str, str]]:
    found = SETTING.match(line.split("#")[0])
    return (found.group(1), found.group(2)) if found else None


def _object(value: object) -> dict[str, object]:
    return cast("dict[str, object]", value) if isinstance(value, dict) else {}
