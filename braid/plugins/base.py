from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


@dataclass(frozen=True)
class Model:
    """One model of an agent's catalog."""

    name: str
    efforts: tuple[str, ...] = ()
    """The efforts this model accepts; empty when the catalog does not say."""
    replaced_by: Optional[str] = None
    """The model its maker names as this one's replacement, when it is being retired."""
    retires: Optional[str] = None
    """The day it stops being served, as YYYY-MM-DD."""


@dataclass(frozen=True)
class Turn:
    """What an agent's own session files say about a worker."""

    moved: float
    """When any session of the worker was last written, as a Unix time."""
    state: str
    """`running`, `ended`, or `unknown` when the latest turn cannot be read."""
    at: float
    """When the latest turn started or ended, as a Unix time."""


class Agent(ABC):
    """A coding agent CLI braid can run. The folder's name is the agent's name, which a person writes in their configuration."""

    skill_prefix: Optional[str] = None
    """What the CLI puts before a skill's name to invoke it, such as `/`. None: a skill is handed over as its markdown."""

    injects_contract = False
    """Whether `prepare` makes the CLI read the worker's contract itself. False: braid puts the contract at the top of the prompt."""

    @abstractmethod
    def available(self) -> bool:
        """Whether this machine can run the CLI: a probe, never a version check."""

    @abstractmethod
    def command(self, worktree: Optional[Path], prompt: str, model: Optional[str], effort: Optional[str]) -> list[str]:
        """The arguments that start the CLI interactively in `worktree` on `prompt`, which must reach it unchanged.

        `model` and `effort` are None unless a person configured them, and then they are passed on as given: the plugin chooses neither.
        `worktree` is None for a seat that is not a worker, such as review: it runs in the worker's worktree but must not be taken for the worker.
        """

    def headless_command(self, worktree: Optional[Path], prompt: str, model: Optional[str], effort: Optional[str]) -> list[str]:
        """As `command`, for a launcher with no terminal. Not supported: `command` is used, which must then not need one."""
        raise NotImplementedError

    def version(self) -> str:
        """The installed CLI's version, one line, for `braid doctor`. Not supported: doctor shows none."""
        raise NotImplementedError

    def models(self) -> Optional[list[Model]]:
        """The models the CLI accepts; None when the catalog cannot be read right now, which is never an error.

        Not supported: a configured model is passed on unchecked.
        """
        raise NotImplementedError

    def efforts(self) -> list[str]:
        """The efforts the CLI accepts. Not supported: the CLI has no effort control, and a configured effort is an error, never dropped."""
        raise NotImplementedError

    def prepare(self, worktree: Path) -> None:
        """Ready a new worker's worktree for the CLI before it starts, such as registering its hooks. Not supported: nothing to ready."""
        raise NotImplementedError

    def turn(self, worktree: Path, since: float) -> Optional[Turn]:
        """The worker's latest turn, from the CLI's sessions written after `since`; None when there is none.

        Fail toward `unknown`. Not supported: a worker's state comes from its status file alone.
        """
        raise NotImplementedError

    def archive(self, worktree: Path, since: float) -> None:
        """Archive, never delete, the sessions a reaped worker left where the CLI lists them. Not supported: they stay there."""
        raise NotImplementedError

    def checkout_probe(self, checkout: Path) -> Optional[str]:
        """One line on what would stop a worker in `checkout` to ask a person something, or None. Not supported: doctor says nothing."""
        raise NotImplementedError


class Launcher(ABC):
    """Where a worker runs so a person can watch it."""

    headless = False
    """Whether a worker here has no terminal, so the agent's headless command is used."""

    owns_worktree = False
    """Whether `forget` removes the worktree's directory too."""

    @abstractmethod
    def available(self) -> bool:
        """Whether it can be used right now: a probe, never a version check."""

    @abstractmethod
    def launch(self, worktree: Path, title: str, command: list[str]) -> None:
        """Start `command` in `worktree` where a person can see it, under `title`; raise BraidError naming the call that failed."""

    def forget(self, worktree: Path) -> None:
        """Undo what `launch` registered, once the worker is reaped. Not supported: there is nothing to undo."""
        raise NotImplementedError

    def send(self, worktree: Path, text: str) -> None:
        """Type `text` into the running worker's terminal. Not supported: braid cannot reach a running worker."""
        raise NotImplementedError


class Source(ABC):
    """Where a feature's slices live."""

    @abstractmethod
    def slices(self, feature: str) -> list[str]:
        """The ids of the feature's slices; raise BraidError saying why when the source cannot be read."""

    @abstractmethod
    def read(self, feature: str, slice_id: str) -> str:
        """The slice's markdown; raise BraidError saying why when it cannot be read."""

    @abstractmethod
    def plan(self, feature: str) -> str:
        """The feature's plan document as it stands, empty when there is none yet; raise BraidError when it cannot be read."""

    @abstractmethod
    def write_plan(self, feature: str, text: str) -> str:
        """Store `text` as the feature's plan document and return where it went, for a person to read."""

    def remove(self, feature: str) -> str:
        """Delete the feature's slices from the checkout, staged, and return the path to commit (ADR 0003).

        Not supported: the slices are the source's to close, and braid leaves them alone.
        """
        raise NotImplementedError


KINDS: dict[str, type[ABC]] = {"agent": Agent, "launcher": Launcher, "source": Source}


def supports(plugin: object, member: str) -> bool:
    base = next(b for b in KINDS.values() if isinstance(plugin, b))
    return getattr(type(plugin), member) is not getattr(base, member)
