import importlib.machinery
import importlib.util
import inspect
import os
import re
import sys
from abc import ABC
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import TypeVar, cast

from braid.domain.repo import primary_checkout
from braid.errors import BraidError
from braid.plugins.base import KINDS

API = 1
BUILTIN = Path(__file__).resolve().parents[2] / "plugins" / "builtin"
# A plugin is a folder holding this file, with any private files beside it.
FILE = "plugin.py"
T = TypeVar("T", bound=ABC)
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")


@dataclass(frozen=True)
class Found:
    kind: str
    name: str
    origin: str
    path: Path


def machine() -> Path:
    return Path(os.environ["HOME"]) / ".config" / "braid" / "plugins"


def roots() -> list[tuple[str, Path]]:
    primary = primary_checkout()
    found = [("repository", primary / ".braid" / "plugins")] if primary else []
    return [*found, ("machine", machine()), ("braid", BUILTIN)]


def checked(kind: str, name: str) -> tuple[str, str]:
    if kind not in KINDS:
        raise BraidError(f"unknown kind '{kind}' — {', '.join(KINDS)}")
    if not NAME.fullmatch(name):
        raise BraidError(f"'{name}' is not a plugin name — letters, digits, - and _")
    return kind, name


def everything() -> list[Found]:
    found: list[Found] = []
    for origin, root in roots():
        for kind in KINDS:
            for path in sorted((root / kind).glob(f"*/{FILE}")):
                found.append(Found(kind, path.parent.name, origin, path.parent))
    return found


def names(kind: str) -> list[str]:
    """Each name of a kind once, in the order a lookup finds them."""
    found: list[str] = []
    for f in everything():
        if f.kind == kind and f.name not in found:
            found.append(f.name)
    return found


def find(kind: str, name: str) -> list[Found]:
    checked(kind, name)
    found = [f for f in everything() if (f.kind, f.name) == (kind, name)]
    if not found:
        raise BraidError(f"no {kind} '{name}' in {', '.join(str(root / kind) for _, root in roots())}")
    return found


def load(found: Found) -> type[ABC]:
    module_name = f"braid-plugin:{found.origin}:{found.kind}:{found.name}"
    loader = importlib.machinery.SourceFileLoader(module_name, str(found.path / FILE))
    spec = importlib.util.spec_from_file_location(module_name, loader.path, loader=loader, submodule_search_locations=[str(found.path)])
    assert spec
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module

    # A repository's .braid/ gets no __pycache__.
    writes, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        loader.exec_module(module)
    except Exception as e:
        raise BraidError(f"{found.path} does not load: {type(e).__name__}: {e}") from None
    finally:
        sys.dont_write_bytecode = writes

    return plugin_class(found, module)


def plugin_class(found: Found, module: ModuleType) -> type[ABC]:
    api: object = getattr(module, "api", None)
    if api != API:
        raise BraidError(f"{found.path} is written for plugin api {api}, and this braid reads api {API} — set api = {API} and update it")

    base = KINDS[found.kind]
    classes = [c for c in vars(module).values() if inspect.isclass(c) and issubclass(c, base) and c.__module__ == module.__name__]
    if len(classes) != 1:
        raise BraidError(f"{found.path} defines {len(classes)} subclasses of {base.__name__}, and a plugin is exactly one")
    return classes[0]


def plugin(base: type[T], name: str) -> T:
    kind = next(k for k, b in KINDS.items() if b is base)
    found = find(kind, name)[0]
    cls = load(found)
    if inspect.isabstract(cls):
        raise BraidError(f"{found.path} lacks the required {', '.join(sorted(cls.__abstractmethods__))} — braid plugin test {kind} {name}")
    return cast(T, cls())
