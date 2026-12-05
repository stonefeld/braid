import difflib
import shutil
from pathlib import Path

from braid import ui
from braid.errors import BraidError
from braid.plugins.base import KINDS
from braid.plugins.contract import check
from braid.plugins.loader import BUILTIN, checked, everything, find, load, machine
from braid.version import version

summary = "list, write, fork, diff, drop and test plugins"
USAGE = "braid plugin list | new|fork|diff|drop|test <kind> <name>"
SKELETONS = Path(__file__).resolve().parents[1] / "plugins" / "skeletons"
FORKED = "forked-from"


def run(args: list[str]) -> None:
    subcommands = {"new": new, "fork": fork, "diff": diff, "drop": drop, "test": test}
    if args == ["list"]:
        return listing()
    if not args or args[0] not in [*subcommands, "list"]:
        raise BraidError(f"unknown subcommand '{args[0] if args else ''}' — {USAGE}")
    if len(args) != 3:
        raise BraidError(f"usage: {USAGE}")
    subcommands[args[0]](*checked(args[1], args[2]))


def listing() -> None:
    found = sorted(everything(), key=lambda f: (list(KINDS).index(f.kind), f.name))
    for f in found:
        shadowed = [g.origin for g in found if (g.kind, g.name) == (f.kind, f.name)]
        if shadowed[0] == f.origin:
            shadows = f"shadows {', '.join(shadowed[1:])}" if shadowed[1:] else ""
            ui.result(f"{f.kind:<9} {f.name:<16} {f.origin:<11} {shadows}".rstrip())
    if not found:
        ui.result("no plugins")


def new(kind: str, name: str) -> None:
    folder = vacant(kind, name)
    folder.mkdir(parents=True)
    shutil.copy(SKELETONS / f"{kind}.py", folder / "__init__.py")
    ui.result(f"wrote {folder / '__init__.py'} — braid plugin test {kind} {name}")


def fork(kind: str, name: str) -> None:
    builtin = BUILTIN / kind / name
    if not (builtin / "__init__.py").is_file():
        raise BraidError(f"no built-in {kind} '{name}' in {BUILTIN / kind}")
    folder = vacant(kind, name)
    shutil.copytree(builtin, folder, ignore=shutil.ignore_patterns("__pycache__"))
    (folder / FORKED).write_text(version() + "\n")
    ui.result(f"forked {builtin} into {folder} — it shadows the built-in until braid plugin drop {kind} {name}")


def diff(kind: str, name: str) -> None:
    folder, builtin = machine() / kind / name, BUILTIN / kind / name
    if not (folder / FORKED).is_file():
        raise BraidError(f"no fork of {kind} '{name}' in {machine() / kind} — braid plugin fork {kind} {name}")
    ui.result(f"fork of braid {(folder / FORKED).read_text().strip()} at {folder}, against braid {version()}")
    names = sorted(files(folder) | files(builtin))
    lines = [line.rstrip("\n") for n in names for line in difflib.unified_diff(text(folder / n), text(builtin / n), f"fork/{n}", f"braid/{n}")]
    for line in lines or ["the fork matches the built-in"]:
        ui.result(line)


def drop(kind: str, name: str) -> None:
    folder = machine() / kind / name
    if not (folder / "__init__.py").is_file():
        raise BraidError(f"no {kind} '{name}' in {machine() / kind}")
    shutil.rmtree(folder)
    ui.result(f"dropped {folder}")


def test(kind: str, name: str) -> None:
    found = find(kind, name)[0]
    problems = check(kind, load(found))
    for problem in problems:
        ui.result(f"  {problem}")
    if problems:
        raise BraidError(f"{kind} {name} at {found.path} breaks its contract")
    ui.result(f"{kind} {name} at {found.path} keeps its contract")


def vacant(kind: str, name: str) -> Path:
    folder = machine() / kind / name
    if folder.exists():
        raise BraidError(f"{folder} already exists — braid plugin drop {kind} {name} first")
    return folder


def files(folder: Path) -> set[str]:
    found = {str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file() and "__pycache__" not in p.parts}
    return found - {FORKED}


def text(path: Path) -> list[str]:
    return path.read_text(errors="replace").splitlines(keepends=True) if path.is_file() else []
