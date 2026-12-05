import re
from pathlib import Path
from typing import NamedTuple, Optional

from braid.domain.config import Config
from braid.errors import BraidError
from braid.plugins.base import Agent, supports
from braid.plugins.loader import plugin
from braid.run import attached

# What init writes where nothing is known: the CLI chooses.
DEFAULT = "default"
VERDICT = "its first line `verdict: land` or `verdict: fix`, then your findings, one per line"
# What each phase must leave behind, added to whatever skill fills the seat (ADR 0006).
ARTIFACTS = {
    "design": "Leave the feature's slices in its source, so that `braid plan --check {subject}` passes.",
    "orchestrate": "Land the feature {subject} on its branch through braid's commands — `braid land`, never by hand; `braid help` lists them.",
    "work": "Commit everything, write what you did and how you verified it to .braid/run/report.md, then run .braid/run/finish. "
    "To ask a person something, write it to .braid/run/ask.md and stop.",
    "review": f"Write your verdict to .braid/run/review.md: {VERDICT}.",
    "audit": f"Write your verdict on the feature {{subject}} to .braid/run/audit.md: {VERDICT}.",
    "learn": "Leave the repository's hooks as executables in .braid/hooks/ or, with --machine, the person's seats in ~/.config/braid/config.ini;"
    " `braid doctor` must pass after.",
}


class Seat(NamedTuple):
    name: str
    agent_name: str
    agent: Agent
    model: Optional[str]
    effort: Optional[str]
    skill: str
    where: str
    """The file and line the seat's agent came from."""


def resolve(config: Config, name: str, complexity: Optional[str] = None) -> Seat:
    agent_name = config.get("agent", name)
    agent = plugin(Agent, agent_name)
    model_label, effort_label = _label(config, name, "model", complexity), _label(config, name, "effort", complexity)
    model, effort = _chosen(config, model_label), _chosen(config, effort_label)

    catalog = agent.models() if supports(agent, "models") else None
    if model and catalog is not None and model not in [m.name for m in catalog]:
        _refuse(config, model_label, f"{agent_name} accepts {', '.join(m.name for m in catalog)}")
    if effort:
        efforts = agent.efforts() if supports(agent, "efforts") else []
        if effort not in efforts:
            _refuse(config, effort_label, f"{agent_name} accepts {', '.join(efforts)}" if efforts else f"{agent_name} has no effort control")

    where = config.entries[f"{name}.agent"].winner.where()
    return Seat(name, agent_name, agent, model, effort, config.get("skill", name), where)


def line(seat: Seat) -> str:
    chosen = f"model {seat.model or 'the CLI chooses'}, effort {seat.effort or 'the CLI chooses'}, skill {seat.skill}"
    return f"{seat.name:<12} {seat.agent_name:<14} {chosen}  {seat.where}"


def prompt(seat: Seat, subject: str) -> str:
    artifact = ARTIFACTS[seat.name].format(subject=subject) + "\n"
    if seat.skill == DEFAULT:
        return artifact

    prefix = seat.agent.skill_prefix
    invoke = f"{prefix}{seat.skill}" if prefix is not None else f"Use the skill '{seat.skill}'."
    return f"{invoke} {subject}".rstrip() + "\n\n" + artifact


def launch(seat: Seat, checkout: Path, subject: str, headless: bool = False) -> int:
    run_folder(checkout)
    started = command(seat, None, prompt(seat, subject), headless)
    return attached(started[0], *started[1:], cwd=checkout)


def command(seat: Seat, worktree: Optional[Path], text: str, headless: bool) -> list[str]:
    if headless and supports(seat.agent, "headless_command"):
        return seat.agent.headless_command(worktree, text, seat.model, seat.effort)
    return seat.agent.command(worktree, text, seat.model, seat.effort)


def run_folder(checkout: Path) -> Path:
    folder = checkout / ".braid" / "run"
    folder.mkdir(parents=True, exist_ok=True)
    # Ignores itself, so the folder is never committed whoever set the repository up.
    (folder / ".gitignore").write_text("*\n")
    return folder


def verdict(path: Path) -> str:
    if not path.is_file():
        raise BraidError(f"no verdict at {path}")
    first = path.read_text(encoding="utf-8").partition("\n")[0].strip()
    found = re.fullmatch(r"verdict: (land|fix)", first)
    if not found:
        raise BraidError(f"{path} does not start with 'verdict: land' or 'verdict: fix'")
    return found[1]


def _label(config: Config, seat: str, key: str, complexity: Optional[str]) -> str:
    """A slice's complexity outranks its seat, for the keys the person set for that complexity."""
    chosen = f"{complexity}.{key}"
    return chosen if complexity and chosen in config.entries else f"{seat}.{key}"


def _chosen(config: Config, label: str) -> Optional[str]:
    section, _, key = label.partition(".")
    value = config.get(key, section)
    return None if value == DEFAULT else value


def _refuse(config: Config, label: str, why: str) -> None:
    winner = config.entries[label].winner
    raise BraidError(f"{winner.where()}: {label} = {winner.value} — {why}")
