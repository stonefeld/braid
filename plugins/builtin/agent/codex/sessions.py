# Codex's session files, filed by date, each naming its working directory in its first line.
# A format nobody promised: an event this does not recognise is a turn it does not know about.

import calendar
import json
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, cast

TURNS = {"task_started": "running", "task_complete": "ended", "turn_aborted": "ended"}
# Codex writes this to sessions that finished long ago, when they are opened: it is not the worker moving.
IDLE = "thread_settings_applied"
TAIL = 65536


@dataclass(frozen=True)
class Session:
    path: Path
    id: str
    own: bool
    """False for a subagent's session, which moves the worker but is never its turn."""
    moved: float


def of(root: Path, worktree: Path, since: float) -> list[Session]:
    """Every session written in `worktree` since `since`, a subagent's included."""
    worktree = worktree.resolve()
    found: list[Session] = []
    for folder, _, names in os.walk(root):
        for name in sorted(names):
            if not name.endswith(".jsonl"):
                continue
            path = Path(folder, name)
            try:
                touched = path.stat().st_mtime
                if touched < since:
                    continue
                with path.open(encoding="utf-8", errors="replace") as handle:
                    meta = _payload(_record(handle.readline()))
            except OSError:
                continue

            cwd = meta.get("cwd")
            if isinstance(cwd, str) and cwd and Path(cwd).resolve() == worktree:
                own = meta.get("thread_source") != "subagent"
                found.append(Session(path, str(meta.get("id") or ""), own, _last_moved(path, touched)))
    return found


def latest_turn(path: Path, fallback: float) -> tuple[str, float]:
    """The last turn event in a session and when it was written; `unknown` when there is none."""
    state, at = "unknown", 0.0
    try:
        with path.open(encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if '"event_msg"' not in line:
                    continue
                record = _record(line)
                kind = _payload(record).get("type")
                if record.get("type") == "event_msg" and isinstance(kind, str) and kind in TURNS:
                    state, at = TURNS[kind], _written(record, fallback)
    except OSError:
        pass
    return state, at


def _last_moved(path: Path, fallback: float) -> float:
    """When the session last recorded work, read off its records: Codex touches the file without working."""
    try:
        with path.open("rb") as handle:
            handle.seek(0, os.SEEK_END)
            handle.seek(max(0, handle.tell() - TAIL))
            lines = handle.read().decode("utf-8", errors="replace").splitlines()
    except OSError:
        return fallback

    for line in reversed(lines):
        record = _record(line)
        if record and _payload(record).get("type") != IDLE:
            return _written(record, fallback)
    return fallback


def _written(record: dict[str, object], fallback: float) -> float:
    stamp = str(record.get("timestamp") or "")[:19]
    try:
        return float(calendar.timegm(time.strptime(stamp, "%Y-%m-%dT%H:%M:%S")))
    except ValueError:
        return float(int(fallback))


def _record(line: str) -> dict[str, object]:
    try:
        value = cast(object, json.loads(line))
    except ValueError:
        return {}
    return cast("dict[str, object]", value) if isinstance(value, dict) else {}


def _payload(record: dict[str, object]) -> dict[str, object]:
    payload: Optional[object] = record.get("payload")
    return cast("dict[str, object]", payload) if isinstance(payload, dict) else {}
