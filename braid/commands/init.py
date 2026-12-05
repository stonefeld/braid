import os
import sys
from pathlib import Path
from typing import Optional

from braid import ui
from braid.domain.config import COMPLEXITIES, SCHEMA, SEATS, personal_file, shown
from braid.domain.repo import primary_checkout
from braid.domain.seat import DEFAULT
from braid.errors import BraidError
from braid.plugins.base import Agent, Launcher
from braid.plugins.loader import names, plugin

summary = "write this machine's and this repository's configuration where there is none; --yes asks nothing"
USAGE = "usage: braid init [--yes]"
# Watched before unwatched; detached always works.
LAUNCHERS = ("orca", "herdr", "tmux", "detached")
SKILLS = {"design": "braid-design", "orchestrate": "braid-orchestrate", "review": "braid-review", "audit": "braid-audit"}
TEAM = f"schema = {SCHEMA}\nsource = files\nkeep_slices = no\nreview = required\naudit = required\n\n[source]\nfolder = docs/specs\n"
IGNORED = ("local.ini", "run/")


def run(args: list[str]) -> int:
    if args not in ([], ["--yes"]):
        raise BraidError(USAGE)
    asks = not args
    if asks and not sys.stdin.isatty():
        raise BraidError("no terminal to confirm on — braid init --yes writes without asking")
    checkout = primary_checkout(Path.cwd())
    if checkout is None:
        raise BraidError("not in a git repository — braid init configures one")
    braid = checkout / ".braid"

    writes: dict[Path, tuple[str, str]] = {}
    home = personal_file()
    if not home.exists():
        writes[home] = _machine()
    if not (braid / "config.ini").exists():
        writes[braid / "config.ini"] = (TEAM, "the team's: slices as files in docs/specs/, review and audit required")
    ignore = braid / ".gitignore"
    kept = ignore.read_text(encoding="utf-8") if ignore.is_file() else ""
    kept += "\n" if kept and not kept.endswith("\n") else ""
    missing = [name for name in IGNORED if name not in kept.split()]
    if missing:
        writes[ignore] = (kept + "".join(f"{name}\n" for name in missing), f"git ignores {', '.join(missing)}")
    profile = _profile(braid, asks)
    if profile:
        local = braid / "local.ini"
        writes[local] = (f"profile = {profile}\n" + (local.read_text(encoding="utf-8") if local.is_file() else ""), f"the profile {profile}, for you")
    hooks = braid / "hooks"

    if not writes and hooks.is_dir():
        ui.result("nothing to write: this machine and this repository are configured — braid doctor checks them")
        return 0
    ui.result("braid init will write:")
    for path, (_, what) in writes.items():
        ui.result(f"  {shown(path):<40} {what}")
    if not hooks.is_dir():
        ui.result(f"  {shown(hooks) + '/':<40} where the repository's hooks go — braid learn writes them")
    if asks and ui.ask("write these? [y/N] ").lower() not in ("y", "yes"):
        ui.result("nothing written")
        return 1

    for path, (text, _) in writes.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    hooks.mkdir(parents=True, exist_ok=True)
    ui.result("written — next, braid learn writes the hooks and braid doctor checks it all")
    return 0


def _machine() -> tuple[str, str]:
    agents = names("agent")
    found = [name for name in agents if plugin(Agent, name).available()]
    if not found:
        raise BraidError(f"no agent braid knows is installed here — braid has {', '.join(agents)}")
    launchers = [name for name in LAUNCHERS if name in names("launcher")]
    launcher = next((name for name in launchers if plugin(Launcher, name).available()), "detached")
    workers = max(1, min(4, (os.cpu_count() or 2) // 2))

    text = f"schema = {SCHEMA}\nagent = {found[0]}\nmax_workers = {workers}\nlauncher = {launcher}\n"
    for section in (*SEATS, *COMPLEXITIES):
        text += f"\n[{section}]\nmodel = {DEFAULT}\neffort = {DEFAULT}\nskill = {SKILLS.get(section, DEFAULT)}\n"
    return text, f"this machine's: agent {found[0]} (found {', '.join(found)}), launcher {launcher}, max_workers {workers}"


def _profile(braid: Path, asks: bool) -> Optional[str]:
    """The profile chosen now, if the repository offers any and none is chosen yet."""
    offered = sorted(path.stem for path in (braid / "profiles").glob("*.ini"))
    local = braid / "local.ini"
    chosen = local.is_file() and any(line.split("=")[0].strip() == "profile" for line in local.read_text(encoding="utf-8").splitlines())
    if not offered or chosen:
        return None

    ui.result(f"this repository offers profiles: {', '.join(offered)} — one is chosen in .braid/local.ini, never imposed")
    while asks:
        answer = ui.ask(f"your profile ({', '.join(offered)}, or none): ")
        if answer in offered:
            return answer
        if answer in ("", "none"):
            return None
    return None
