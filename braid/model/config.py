import difflib
import os
import re
from pathlib import Path
from typing import Callable, NamedTuple, Optional

from braid import BraidError
from braid.run import git

SCHEMA = "1"
SEATS = ("design", "orchestrate", "work", "review", "audit")
COMPLEXITIES = ("low", "standard", "high")
MACHINE = ("max_workers", "launcher")


class Key(NamedTuple):
    owner: str
    valid: Callable[[str], bool]
    expected: str


def _name(value: str) -> bool:
    return re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", value) is not None


def _count(value: str) -> bool:
    return re.fullmatch(r"[1-9][0-9]*", value) is not None


def _choice(*values: str) -> Key:
    return Key("team", frozenset(values).__contains__, " or ".join(values))


NAME = "a name: letters, digits, '.', '_' or '-'"
TEXT = "a value on one line"
PERSON = {"agent": Key("person", _name, NAME), "model": Key("person", bool, TEXT), "effort": Key("person", _name, NAME), "skill": Key("person", bool, TEXT)}
# Labels are "key" at the top of a file and "section.key" under [section]; the order is how braid config lists them.
KEYS: dict[str, Key] = {
    "schema": Key("team", {SCHEMA}.__contains__, f"{SCHEMA}, braid's schema"),
    "source": Key("team", _name, NAME),
    "source.launchable_label": Key("team", bool, TEXT),
    "keep_slices": _choice("yes", "no"),
    "review": _choice("required", "optional"),
    "audit": _choice("required", "optional"),
    "agent": PERSON["agent"],
    "max_workers": Key("person", _count, "a whole number above 0"),
    "launcher": Key("person", _name, NAME),
    "profile": Key("person", _name, NAME),
    **{f"{seat}.{key}": spec for seat in SEATS for key, spec in PERSON.items()},
    **{f"{level}.{key}": spec for level in COMPLEXITIES for key, spec in PERSON.items() if key != "agent"},
}


class Line(NamedTuple):
    path: Path
    number: int
    label: str
    value: str

    def where(self) -> str:
        return f"{shown(self.path)}:{self.number}"


class Entry(NamedTuple):
    winner: Line
    overridden: list[Line]


def _home() -> Path:
    return Path(os.environ["HOME"])


def shown(path: Path) -> str:
    try:
        return "~/" + str(path.resolve().relative_to(_home().resolve()))
    except ValueError:
        return str(path)


def _read(path: Path, kind: str) -> dict[str, Line]:
    lines: dict[str, Line] = {}
    if not path.is_file():
        return lines
    section = ""
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        text = re.sub(r"(^|\s)[#;].*", "", raw).strip()
        where = f"{shown(path)}:{number}"
        header = re.fullmatch(r"\[\s*(.*?)\s*\]", text)
        if not text or header:
            section = header[1] if header else section
            continue
        key, equals, value = (part.strip() for part in text.partition("="))
        if not equals or not key:
            raise BraidError(f"{where}: expected 'key = value' or '[section]', not '{raw.strip()}'")
        line = Line(path, number, f"{section}.{key}" if section else key, value)
        _check(line, kind, where)
        if line.label in lines:
            raise BraidError(f"{where}: {line.label} is already set on line {lines[line.label].number}")
        lines[line.label] = line
    return lines


def _check(line: Line, kind: str, where: str) -> None:
    spec = KEYS.get(line.label)
    if spec is None:
        close = difflib.get_close_matches(line.label, KEYS, n=1)
        raise BraidError(f"{where}: unknown key '{line.label}'" + (f" — did you mean '{close[0]}'?" if close else ""))
    if spec.owner == "team" and kind != "team":
        raise BraidError(f"{where}: {line.label} is the team's — set it in .braid/config.ini")
    if spec.owner == "person" and kind == "team":
        raise BraidError(f"{where}: {line.label} is the person's — set it in .braid/local.ini or ~/.config/braid/config.ini")
    if line.label == "profile" and kind != "local":
        raise BraidError(f"{where}: profile is chosen in .braid/local.ini, the person's file for this repository")
    if line.label in MACHINE and kind == "profile":
        raise BraidError(f"{where}: {line.label} belongs to this machine — a profile cannot set it")
    if not spec.valid(line.value):
        raise BraidError(f"{where}: {line.label} = {line.value} — expected {spec.expected}")


def _own(lines: dict[str, Line], label: str) -> Optional[Line]:
    seat, _, key = label.rpartition(".")
    # A top-level agent covers every seat of its own file.
    return lines.get(label) or (lines.get("agent") if key == "agent" and seat in SEATS else None)


class Config:
    def __init__(self, checkout: Optional[Path], home: Path) -> None:
        braid = checkout / ".braid" if checkout else None
        self.team = braid / "config.ini" if braid else None
        self.local = braid / "local.ini" if braid else None
        self.home = home
        team = _read(self.team, "team") if self.team else {}
        local = _read(self.local, "local") if self.local else {}
        profile: dict[str, Line] = {}
        if braid and "profile" in local:
            choice = local["profile"]
            path = braid / "profiles" / f"{choice.value}.ini"
            if not path.is_file():
                raise BraidError(f"{choice.where()}: no profile '{choice.value}' — {shown(path)} does not exist")
            profile = _read(path, "profile")
        if self.team and self.team.is_file() and "schema" not in team:
            raise BraidError(f"{shown(self.team)}: schema is not set — add 'schema = {SCHEMA}'")
        person = [local, profile, _read(home, "home")]
        self.entries: dict[str, Entry] = {}
        for label, spec in KEYS.items():
            found = [team.get(label)] if spec.owner == "team" else [_own(lines, label) for lines in person]
            lines = [line for line in found if line]
            if label == "max_workers":
                lines.sort(key=lambda line: int(line.value))
            if lines:
                self.entries[label] = Entry(lines[0], lines[1:])

    def get(self, key: str, section: str = "") -> str:
        label = f"{section}.{key}" if section else key
        if label in self.entries:
            return self.entries[label].winner.value
        if KEYS[label].owner == "team":
            raise BraidError(f"{label} is not set — the team sets it in {shown(self.team) if self.team else '.braid/config.ini'}")
        files = [shown(self.local)] if self.local else []
        raise BraidError(f"{label} is not set — set it in {' or '.join([*files, shown(self.home)])}")


def primary_checkout(cwd: Path) -> Optional[Path]:
    try:
        common = git("rev-parse", "--git-common-dir", cwd=cwd)
    except BraidError:
        return None
    return (cwd / common).resolve().parent


def load(cwd: Path) -> Config:
    return Config(primary_checkout(cwd), _home() / ".config" / "braid" / "config.ini")
