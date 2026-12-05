import difflib
import re
import sys
from pathlib import Path
from typing import Optional

import braid
from braid import ui
from braid.domain import config, hooks, seat
from braid.domain.config import SEATS, Config, Line
from braid.domain.repo import primary_checkout
from braid.errors import BraidError
from braid.plugins.base import Agent, Launcher, supports
from braid.plugins.loader import names, plugin
from braid.run import git
from braid.version import version

summary = "check this machine and repository can run a wave; --fix takes the replacements agents name for retiring models"
ROOT = Path(braid.__file__).resolve().parents[1]
GIT = (2, 20)
PYTHON = (3, 9)
# Seats a wave always needs; review and audit only when the team requires them.
NEEDED = ("design", "orchestrate", "work")
HOOKS = ("setup", "gate", "teardown", "teardown-feature")


class Report:
    def __init__(self) -> None:
        self.failed = False

    def __call__(self, status: str, text: str) -> None:
        self.failed = self.failed or status == "fail"
        ui.result(f"  {status:<5} {text}")


def run(args: list[str]) -> int:
    if args not in ([], ["--fix"]):
        raise BraidError("usage: braid doctor [--fix]")
    report = Report()
    checkout = primary_checkout(Path.cwd())

    ui.result("machine")
    _versions(report)
    agents = _agents(report)
    for name in names("launcher"):
        try:
            available = plugin(Launcher, name).available()
        except BraidError as e:
            report("fail", str(e))
            continue
        report("ok" if available else "info", f"launcher {name}" if available else f"launcher {name} is not available")

    ui.result("configuration")
    try:
        settings = config.load(Path.cwd())
    except BraidError as e:
        report("fail", str(e))
        return 1
    _seats(report, settings, agents)
    retiring = _models(report, settings, agents)

    if checkout:
        ui.result(f"repository {checkout}")
        if not (checkout / ".braid" / "config.ini").is_file():
            report("fail", f"no {checkout / '.braid' / 'config.ini'} — braid init writes it")
        _hooks(report, Path(git("rev-parse", "--show-toplevel")))
        for name, agent in agents.items():
            if agent and agent.available() and supports(agent, "checkout_probe"):
                problem = agent.checkout_probe(checkout)
                report("warn" if problem else "ok", problem or f"{name} can work here")

    if args:
        _fix(retiring)
    return 1 if report.failed else 0


def _versions(report: Report) -> None:
    installed, ref = version(), ROOT / "REF"
    if ref.is_file():
        source = ref.read_text(encoding="utf-8").strip()
        released = source == f"v{installed}"
        report("ok" if released else "warn", f"braid {installed} from {source}" + ("" if released else ", not a release"))
    else:
        report("ok", f"braid {installed}, the checkout at {ROOT}")
    found = re.search(r"(\d+)\.(\d+)[.\d]*", git("--version"))
    shown = found[0] if found else "of unknown version"
    if found and (int(found[1]), int(found[2])) >= GIT:
        report("ok", f"git {shown}")
    else:
        report("fail", f"git {shown} — braid needs {GIT[0]}.{GIT[1]} or newer, for the per-worktree push guard")
    python = ".".join(str(n) for n in sys.version_info[:3])
    report("ok" if sys.version_info[:2] >= PYTHON else "fail", f"python {python}")


def _hooks(report: Report, here: Path) -> None:
    for name in HOOKS:
        try:
            hook = hooks.find(here, name)
        except BraidError as e:
            report("fail", str(e))
            continue
        if hook:
            report("ok", f"hook {name}: {hook}")
        elif name == "gate":
            report("warn", f"no gate hook in {here / hooks.FOLDER} — nothing lands until there is one, even one that exits 0 (ADR 0004)")
        else:
            report("info", f"no {name} hook")


def _agents(report: Report) -> dict[str, Optional[Agent]]:
    agents: dict[str, Optional[Agent]] = {}
    for name in names("agent"):
        try:
            agent = agents[name] = plugin(Agent, name)
        except BraidError as e:
            agents[name] = None
            report("fail", str(e))
            continue
        if not agent.available():
            report("info", f"agent {name} is not installed")
            continue
        try:
            version = f" {agent.version()}" if supports(agent, "version") else ""
        except BraidError:
            version = " of unknown version"
        report("ok", f"agent {name}{version}")
    return agents


def _seats(report: Report, settings: Config, agents: dict[str, Optional[Agent]]) -> None:
    for name in SEATS:
        if name not in NEEDED and not (name in settings.entries and settings.get(name) == "required"):
            continue
        try:
            resolved = seat.resolve(settings, name)
        except BraidError as e:
            report("fail", str(e))
            continue
        agent = agents.get(resolved.agent_name) or resolved.agent
        if agent.available():
            report("ok", seat.line(resolved))
        else:
            report("fail", f"{seat.line(resolved)} — {resolved.agent_name} is not installed")


def _models(report: Report, settings: Config, agents: dict[str, Optional[Agent]]) -> list[tuple[Line, str]]:
    """Each configured model checked against its agent's catalog; the retiring ones, with their replacement."""
    retiring: list[tuple[Line, str]] = []
    for label, entry in settings.entries.items():
        section, _, key = label.rpartition(".")
        owner = settings.entries.get(f"{section if section in SEATS else 'work'}.agent")
        agent = agents.get(owner.winner.value) if owner else None
        line = entry.winner
        if key != "model" or not owner or not agent or line.value == seat.DEFAULT:
            continue

        catalog = agent.models() if supports(agent, "models") else None
        known = [m for m in catalog or [] if m.name == line.value]
        # A seat's model outside the catalog has already failed with its seat.
        if catalog is not None and not known and section not in SEATS:
            report("fail", f"{line.where()}: {label} = {line.value} — {owner.winner.value} accepts {', '.join(m.name for m in catalog)}")
        for model in known:
            if model.replaced_by:
                when = f"retires {model.retires}" if model.retires else "is retiring"
                report("warn", f"{line.where()}: {label} = {line.value} {when} — {owner.winner.value} names {model.replaced_by}; braid doctor --fix takes it")
                retiring.append((line, model.replaced_by))
    return retiring


def _fix(retiring: list[tuple[Line, str]]) -> None:
    if not retiring:
        ui.result("nothing to fix")
        return
    for path in sorted({line.path for line, _ in retiring}):
        before = path.read_text(encoding="utf-8").splitlines(keepends=True)
        after = list(before)
        for line, replacement in retiring:
            if line.path == path:
                key, equals, value = after[line.number - 1].partition("=")
                after[line.number - 1] = key + equals + value.replace(line.value, replacement, 1)
        path.write_text("".join(after), encoding="utf-8")
        for text in difflib.unified_diff(before, after, config.shown(path), config.shown(path)):
            ui.result(text.rstrip("\n"))
