import hashlib
import os
import shutil
import tempfile
import time
from pathlib import Path

from braid import ui
from braid.domain import schema
from braid.domain.config import SCHEMA, personal_file, shown
from braid.domain.repo import primary_checkout
from braid.errors import BraidError
from braid.plugins.loader import everything
from braid.run import git
from braid.run import run as run_process
from braid.version import version

summary = "replace braid's own files with another version, migrate your configuration, then test your plugins on it"
USAGE = "braid upgrade [--ref REF | --from DIR | --migrate]"
REPO = "https://github.com/stonefeld/braid"
ROOT = Path(__file__).resolve().parents[2]


def run(args: list[str]) -> None:
    if args == ["--migrate"]:
        return migrate()
    if not (args == [] or (len(args) == 2 and args[0] in ("--ref", "--from"))):
        raise BraidError(f"usage: {USAGE}")
    if not (ROOT / "manifest").is_file():
        raise BraidError(f"braid at {ROOT} was not installed by install.sh — update it with git")
    own = sorted({(f.kind, f.name) for f in everything() if f.origin != "braid"})
    before = version()

    with tempfile.TemporaryDirectory() as scratch:
        if args[:1] == ["--from"]:
            source, ref = Path(args[1]).resolve(), ""
        else:
            ref = args[1] if args else latest()
            source = fetched(ref, Path(scratch))
        if not (source / "install.sh").is_file():
            raise BraidError(f"{source} has no install.sh — it is not braid")
        save_edits()
        # Into this installation's own directory, whatever XDG_DATA_HOME says now; the link to it stays.
        env = [f"XDG_DATA_HOME={ROOT.parent}", *([f"BRAID_INSTALL_REF={ref}"] if ref else [])]
        run_process("env", *env, "sh", str(source / "install.sh"), "--no-symlink")
    ui.result(f"braid {before} → {version()}")
    # By the braid just installed, which alone knows its own schema.
    ui.result(run_process(str(ROOT / "bin" / "braid"), "upgrade", "--migrate"))

    broke: list[str] = []
    for kind, name in own:
        try:
            ui.result(run_process(str(ROOT / "bin" / "braid"), "plugin", "test", kind, name))
        except BraidError as e:
            ui.result(e.stderr.strip() or str(e))
            broke.append(f"{kind} {name}")
    if broke:
        raise BraidError(f"braid {version()} is installed, and these plugins of yours broke: {', '.join(broke)} — braid plugin test <kind> <name>")


def migrate() -> None:
    checkout = primary_checkout(Path.cwd())
    paths = [personal_file(), *([checkout / ".braid" / "config.ini"] if checkout else [])]
    diff = [line for path in paths for line in schema.migrate(path)]
    for line in diff or [f"nothing to migrate: {' and '.join(shown(path) for path in paths)} at schema {SCHEMA}"]:
        ui.result(line)


def latest() -> str:
    tags = git("ls-remote", "--sort=-v:refname", "--tags", "--refs", REPO, "v*").splitlines()
    return tags[0].split("refs/tags/", 1)[1] if tags else "main"


def fetched(ref: str, scratch: Path) -> Path:
    archive = scratch / "braid.tar.gz"
    run_process("curl", "-fsSL", "-o", str(archive), f"{REPO}/archive/{ref}.tar.gz")
    run_process("tar", "-xzf", str(archive), "-C", str(scratch))
    found = sorted(scratch.glob("braid-*"))
    if not found:
        raise BraidError(f"the archive of {ref} has no braid in it")
    return found[0]


def save_edits() -> None:
    """Copy aside every file braid shipped that was edited since, before the install replaces it."""
    state = os.environ.get("XDG_STATE_HOME") or str(Path(os.environ["HOME"]) / ".local" / "state")
    saved = Path(state) / "braid" / "replaced" / time.strftime("%Y%m%d-%H%M%S")
    for line in (ROOT / "manifest").read_text().splitlines():
        digest, rel = line.split("  ", 1)
        path = ROOT / rel
        if digest != "unhashed" and path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            (saved / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, saved / rel)
            ui.result(f"edited in place, saved before it is replaced: {saved / rel} — a fork keeps a change across upgrades")
