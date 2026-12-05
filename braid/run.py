import subprocess

from braid import BraidError


def run(program, *args, cwd=None):
    try:
        done = subprocess.run(
            [program, *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace"
        )
    except OSError as e:
        raise BraidError(f"cannot run {program}: {e.strerror}: {e.filename}") from None
    if done.returncode != 0:
        reason = done.stderr.strip() or f"exit {done.returncode}"
        raise BraidError(f"{program} {' '.join(args)}: {reason}", stderr=done.stderr)
    return done.stdout.strip()


def git(*args, cwd=None):
    return run("git", *args, cwd=cwd)
