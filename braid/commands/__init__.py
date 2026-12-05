import importlib
import pkgutil
from typing import Optional, Protocol, cast


class Command(Protocol):
    summary: str

    def run(self, args: list[str]) -> Optional[int]: ...


def registry() -> dict[str, Command]:
    return {m.name: cast(Command, importlib.import_module(f"{__name__}.{m.name}")) for m in pkgutil.iter_modules(__path__)}
