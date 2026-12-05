import re
from pathlib import Path
from typing import NamedTuple, Optional

from braid import BraidError
from braid.domain.config import Config
from braid.plugins import Agent, supports
from braid.plugins.loader import plugin
from braid.run import attached

# What init writes where nothing is known: the CLI chooses.
DEFAULT = "default"
VERDICT = "its first line `verdict: land` or `verdict: fix`, then your findings, one per line"
# What each phase must leave behind, added to whatever skill fills the seat (ADR 0006).
ARTIFACTS = {
    "design": "Leave the feature's slices in its source, so that `braid plan --check {subject}` passes.",
    "orchestrate": "Land the feature {subject} on its branch through braid's commands — `braid land`, never by hand; `braid help` lists them.",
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


def resolve(config: Config, name: str) -> Seat:
    agent_name = config.get("agent", name)
    agent = plugin(Agent, agent_name)
    model, effort = _chosen(config, name, "model"), _chosen(config, name, "effort")

    catalog = agent.models() if supports(agent, "models") else None
    if model and catalog is not None and model not in [m.name for m in catalog]:
        _refuse(config, name, "model", f"{agent_name} accepts {', '.join(m.name for m in catalog)}")
    if effort:
        efforts = agent.efforts() if supports(agent, "efforts") else []
        if effort not in efforts:
            _refuse(config, name, "effort", f"{agent_name} accepts {', '.join(efforts)}" if efforts else f"{agent_name} has no effort control")

    where = config.entries[f"{name}.agent"].winner.where()
    return Seat(name, agent_name, agent, model, effort, config.get("skill", name), where)


def line(seat: Seat) -> str:
    chosen = f"model {seat.model or 'the CLI chooses'}, effort {seat.effort or 'the CLI chooses'}, skill {seat.skill}"
    return f"{seat.name:<12} {seat.agent_name:<14} {chosen}  {seat.where}"


def prompt(seat: Seat, subject: str) -> str:
    prefix = seat.agent.skill_prefix
    invoke = f"{prefix}{seat.skill}" if prefix is not None else f"Use the skill '{seat.skill}'."
    return f"{invoke} {subject}".rstrip() + "\n\n" + ARTIFACTS[seat.name].format(subject=subject) + "\n"


def launch(seat: Seat, checkout: Path, subject: str, headless: bool = False) -> int:
    run_folder(checkout)
    text = prompt(seat, subject)
    if headless and supports(seat.agent, "headless_command"):
        command = seat.agent.headless_command(checkout, text, seat.model, seat.effort)
    else:
        command = seat.agent.command(checkout, text, seat.model, seat.effort)
    return attached(command[0], *command[1:], cwd=checkout)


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


def _chosen(config: Config, seat: str, key: str) -> Optional[str]:
    value = config.get(key, seat)
    return None if value == DEFAULT else value


def _refuse(config: Config, seat: str, key: str, why: str) -> None:
    winner = config.entries[f"{seat}.{key}"].winner
    raise BraidError(f"{winner.where()}: {seat}.{key} = {winner.value} — {why}")
