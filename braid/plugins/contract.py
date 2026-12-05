import tempfile
from abc import ABC
from pathlib import Path
from typing import Callable, Optional, Union, cast

from braid.plugins.base import KINDS, Agent, Launcher, Model, supports

PROMPT = "Build it — naïve 'quotes', \"$HOME\", `ticks`;\nand a second line"
MODEL = "model-under-test"
Build = Callable[[Optional[Path], str, Optional[str], Optional[str]], object]


def check(kind: str, cls: type[ABC]) -> list[str]:
    """Every way `cls` breaks the contract of its kind, one line each; empty when it keeps it."""
    if not issubclass(cls, KINDS[kind]):
        return [f"{cls.__name__} is not a subclass of {KINDS[kind].__name__}"]
    if cls.__abstractmethods__:
        return [f"missing required member '{m}'" for m in sorted(cls.__abstractmethods__)]

    try:
        plugin = cls()
    except Exception as e:
        return [f"{cls.__name__}() fails: {type(e).__name__}: {e}"]

    try:
        if isinstance(plugin, Agent):
            return _available(plugin) + _agent(plugin)
        if isinstance(plugin, Launcher):
            return _available(plugin) + _typed(plugin, "headless", bool) + _typed(plugin, "owns_worktree", bool)
        return []
    except Exception as e:
        return [f"raises {type(e).__name__}: {e}"]


def _available(plugin: Union[Agent, Launcher]) -> list[str]:
    answer = cast(object, plugin.available())
    return [] if isinstance(answer, bool) else ["available does not return a bool"]


def _agent(plugin: Agent) -> list[str]:
    problems = _typed(plugin, "injects_contract", bool) + _typed(plugin, "skill_prefix", str, type(None))
    if plugin.skill_prefix == "":
        problems.append("skill_prefix is empty; None hands a skill over as its markdown")

    efforts: list[str] = []
    if supports(plugin, "efforts"):
        named = _strings(plugin.efforts())
        if named is None:
            problems.append("efforts does not return a list of names")
        efforts = named or []

    if supports(plugin, "models"):
        models = cast(object, plugin.models())
        if models is not None and not (isinstance(models, list) and all(isinstance(m, Model) for m in cast("list[object]", models))):
            problems.append("models returns neither None nor a list of Model")

    problems += _command("command", plugin.command, efforts[:1])
    if supports(plugin, "headless_command"):
        problems += _command("headless_command", plugin.headless_command, efforts[:1])
    return problems


def _command(member: str, build: Build, efforts: list[str]) -> list[str]:
    with tempfile.TemporaryDirectory() as folder:
        worktree = Path(folder)
        plain = _strings(build(worktree, PROMPT, None, None))
        if not plain:
            return [f"{member} does not return a non-empty list of strings"]

        problems: list[str] = []
        try:
            build(None, PROMPT, None, None)
        except Exception as e:
            problems.append(f"{member} fails for a seat that is not a worker: {type(e).__name__}")
        if not any(PROMPT in arg for arg in plain):
            problems.append(f"{member} drops or changes the prompt")

        with_model = _strings(build(worktree, PROMPT, MODEL, None)) or []
        if not any(MODEL in arg for arg in with_model):
            problems.append(f"{member} drops the model")

        for effort in efforts:
            added = set(_strings(build(worktree, PROMPT, None, effort)) or []) - set(plain)
            if not any(effort in arg for arg in added):
                problems.append(f"{member} drops the effort '{effort}'")
        return problems


def _typed(plugin: object, member: str, *types: type) -> list[str]:
    value: object = getattr(plugin, member)
    if isinstance(value, types):
        return []
    return [f"{member} is {value!r}, not {' or '.join(t.__name__ for t in types)}"]


def _strings(value: object) -> Optional[list[str]]:
    """`value` when it is a list of non-empty strings, which a plugin's return value is not trusted to be."""
    if not isinstance(value, list):
        return None
    items = cast("list[object]", value)
    return cast("list[str]", items) if all(isinstance(i, str) and i for i in items) else None
