import os
import subprocess
from pathlib import Path
from typing import Optional, Union

from braid.errors import BraidError


def run(program: str, *args: str, cwd: Optional[Union[str, Path]] = None) -> str:
    try:
        done = subprocess.run([program, *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    except OSError as e:
        raise BraidError(f"cannot run {program}: {e.strerror}: {e.filename}") from None
    if done.returncode != 0:
        reason = done.stderr.strip() or f"exit {done.returncode}"
        raise BraidError(f"{program} {' '.join(args)}: {reason}", stderr=done.stderr)
    return done.stdout.strip()


def git(*args: str, cwd: Optional[Union[str, Path]] = None) -> str:
    return run("git", *args, cwd=cwd)


# On the terminal braid has, for a session a person or an orchestrator watches; returns its exit status.
def attached(program: str, *args: str, cwd: Optional[Union[str, Path]] = None) -> int:
    try:
        return subprocess.run([program, *args], cwd=cwd).returncode
    except OSError as e:
        raise BraidError(f"cannot run {program}: {e.strerror}: {e.filename}") from None


# To completion, with `env` over braid's own and its output in `log`; returns its exit status.
def logged(program: str, *args: str, cwd: Union[str, Path], env: dict[str, str], log: Path) -> int:
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("w", encoding="utf-8") as out:
        try:
            done = subprocess.run([program, *args], cwd=cwd, env={**os.environ, **env}, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT)
        except OSError as e:
            raise BraidError(f"cannot run {program}: {e.strerror}: {e.filename}") from None
    return done.returncode
