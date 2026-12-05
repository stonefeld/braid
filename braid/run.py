from __future__ import annotations

import subprocess
from pathlib import Path

from braid import BraidError


def run(program: str, *args: str, cwd: str | Path | None = None) -> str:
    try:
        done = subprocess.run([program, *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    except OSError as e:
        raise BraidError(f"cannot run {program}: {e.strerror}: {e.filename}") from None
    if done.returncode != 0:
        reason = done.stderr.strip() or f"exit {done.returncode}"
        raise BraidError(f"{program} {' '.join(args)}: {reason}", stderr=done.stderr)
    return done.stdout.strip()


def git(*args: str, cwd: str | Path | None = None) -> str:
    return run("git", *args, cwd=cwd)
