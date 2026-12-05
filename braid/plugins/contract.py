import tempfile
from abc import ABC
from pathlib import Path
from typing import Callable, Optional, cast

from braid.plugins import KINDS, Agent, Launcher, Model, supports

PROMPT = "Build it — naïve 'quotes', \"$HOME\", `ticks`;\nand a second line"


def check(kind: str, cls: type[ABC]) -> list[str]:
    """Every way `cls` breaks the contract of its kind, one line each; empty when it keeps it."""
    if not issubclass(cls, KINDS[kind]):
        return [f"{cls.__name__} is not a subclass of {KINDS[kind].__name__}"]
    missing = [f"missing required member '{m}'" for m in sorted(cls.__abstractmethods__)]
    if missing:
        return missing
    try:
        plugin = cls()
    except Exception as e:
        return [f"{cls.__name__}() fails: {type(e).__name__}: {e}"]
    try:
        available = cast(object, plugin.available() if isinstance(plugin, (Agent, Launcher)) else True)
        problems = [] if isinstance(available, bool) else ["available does not return a bool"]
        if isinstance(plugin, Agent):
            return problems + agent(plugin)
        if isinstance(plugin, Launcher):
            return problems + typed(plugin, "headless", bool) + typed(plugin, "owns_worktree", bool)
        return problems
    except Exception as e:
        return [f"raises {type(e).__name__}: {e}"]


def typed(plugin: object, member: str, *types: type) -> list[str]:
    value: object = getattr(plugin, member)
    return [] if isinstance(value, types) else [f"{member} is {value!r}, not {' or '.join(t.__name__ for t in types)}"]


def strings(value: object) -> Optional[list[str]]:
    """`value` when it is a list of non-empty strings, which a plugin's return value is not trusted to be."""
    items = cast("list[object]", value) if isinstance(value, list) else [None]
    return cast("list[str]", items) if all(isinstance(i, str) and i for i in items) else None


def agent(plugin: Agent) -> list[str]:
    problems = typed(plugin, "injects_contract", bool) + typed(plugin, "skill_prefix", str, type(None))
    if plugin.skill_prefix == "":
        problems.append("skill_prefix is empty; None hands a skill over as its markdown")
    efforts = strings(plugin.efforts()) if supports(plugin, "efforts") else []
    if efforts is None:
        problems.append("efforts does not return a list of names")
    if supports(plugin, "models"):
        models = cast(object, plugin.models())
        if models is not None and not (isinstance(models, list) and all(isinstance(m, Model) for m in cast("list[object]", models))):
            problems.append("models returns neither None nor a list of Model")
    members = ["command", "headless_command"] if supports(plugin, "headless_command") else ["command"]
    for member in members:
        problems += command(member, getattr(plugin, member), (efforts or [])[:1])
    return problems


def command(member: str, build: Callable[[Path, str, Optional[str], Optional[str]], object], efforts: list[str]) -> list[str]:
    with tempfile.TemporaryDirectory() as folder:
        worktree = Path(folder)
        plain = build(worktree, PROMPT, None, None)
        argv = strings(plain)
        if not argv:
            return [f"{member} returns {plain!r}, not a non-empty list of strings"]
        problems = [] if any(PROMPT in a for a in argv) else [f"{member} drops or changes the prompt"]
        if not any("model-under-test" in a for a in strings(build(worktree, PROMPT, "model-under-test", None)) or []):
            problems.append(f"{member} drops the model")
        for effort in efforts:
            if not any(effort in a for a in set(strings(build(worktree, PROMPT, None, effort)) or []) - set(argv)):
                problems.append(f"{member} drops the effort '{effort}'")
        return problems
