import difflib
import os
import re
from pathlib import Path
from typing import NamedTuple, Optional

from braid.domain.repo import primary_checkout
from braid.errors import BraidError

SCHEMA = "1"
SEATS = ("design", "orchestrate", "work", "review", "audit")
COMPLEXITIES = ("low", "standard", "high")
MACHINE_KEYS = ("max_workers", "launcher")

NAME = r"[A-Za-z0-9][A-Za-z0-9._-]*"
NAME_EXPECTED = "a name: letters, digits, '.', '_' or '-'"
LINE = r".+"
LINE_EXPECTED = "a value on one line"
# Each step starts with a letter or digit, so it never climbs out of the repository with "..".
FOLDER = rf"{NAME}(/{NAME})*"
FOLDER_EXPECTED = "a folder inside the repository, such as docs/specs"


class Key(NamedTuple):
    owner: str
    pattern: str
    expected: str


SEAT_KEYS = {
    "agent": Key("person", NAME, NAME_EXPECTED),
    "model": Key("person", LINE, LINE_EXPECTED),
    "effort": Key("person", NAME, NAME_EXPECTED),
    "skill": Key("person", LINE, LINE_EXPECTED),
}
# "key" at the top of a file and "section.key" under [section]; braid config lists them in this order.
KEYS: dict[str, Key] = {
    "schema": Key("team", SCHEMA, f"{SCHEMA}, braid's schema"),
    "source": Key("team", NAME, NAME_EXPECTED),
    "source.folder": Key("team", FOLDER, FOLDER_EXPECTED),
    "source.launchable_label": Key("team", LINE, LINE_EXPECTED),
    "keep_slices": Key("team", "yes|no", "yes or no"),
    "review": Key("team", "required|none", "required or none"),
    "audit": Key("team", "required|none", "required or none"),
    "agent": SEAT_KEYS["agent"],
    "max_workers": Key("person", "[1-9][0-9]*", "a whole number above 0"),
    "launcher": Key("person", NAME, NAME_EXPECTED),
    "profile": Key("person", NAME, NAME_EXPECTED),
    **{f"{seat}.{key}": spec for seat in SEATS for key, spec in SEAT_KEYS.items()},
    **{f"{level}.{key}": spec for level in COMPLEXITIES for key, spec in SEAT_KEYS.items() if key != "agent"},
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


class Config:
    def __init__(self, checkout: Optional[Path], home: Path) -> None:
        braid = checkout / ".braid" if checkout else None
        self.team = braid / "config.ini" if braid else None
        self.local = braid / "local.ini" if braid else None
        self.home = home

        team = _read(self.team, "team") if self.team else {}
        if self.team and self.team.is_file() and "schema" not in team:
            raise BraidError(f"{shown(self.team)}: schema is not set — add 'schema = {SCHEMA}'")

        local = _read(self.local, "local") if self.local else {}
        profile = _profile(braid, local["profile"]) if braid and "profile" in local else {}
        person = [local, profile, _read(home, "home")]

        self.entries: dict[str, Entry] = {}
        for label, spec in KEYS.items():
            found = [team.get(label)] if spec.owner == "team" else [_own(lines, label) for lines in person]
            lines = [line for line in found if line]
            if lines:
                self.entries[label] = Entry(lines[0], lines[1:])

    def get(self, key: str, section: str = "") -> str:
        label = f"{section}.{key}" if section else key
        if label in self.entries:
            return self.entries[label].winner.value

        if KEYS[label].owner == "team":
            team = shown(self.team) if self.team else ".braid/config.ini"
            raise BraidError(f"{label} is not set — the team sets it in {team}")
        files = [shown(self.local)] if self.local else []
        raise BraidError(f"{label} is not set — set it in {' or '.join([*files, shown(self.home)])}")


def load(cwd: Path) -> Config:
    return Config(primary_checkout(cwd), personal_file())


def personal_file() -> Path:
    """The person's configuration for every repository on this machine."""
    return _home() / ".config" / "braid" / "config.ini"


def shown(path: Path) -> str:
    try:
        return "~/" + str(path.resolve().relative_to(_home().resolve()))
    except ValueError:
        return str(path)


def _home() -> Path:
    return Path(os.environ["HOME"])


def _read(path: Path, kind: str) -> dict[str, Line]:
    lines: dict[str, Line] = {}
    if not path.is_file():
        return lines

    section = ""
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        text = re.sub(r"(^|\s)[#;].*", "", raw).strip()
        header = re.fullmatch(r"\[\s*(.*?)\s*\]", text)
        if header:
            section = header[1]
            continue
        if not text:
            continue

        where = f"{shown(path)}:{number}"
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

    # Both files carry a schema, so a migration knows what it reads; the team's is the one in effect.
    if spec.owner == "team" and kind != "team" and not (line.label == "schema" and kind == "home"):
        raise BraidError(f"{where}: {line.label} is the team's — set it in .braid/config.ini")
    if spec.owner == "person" and kind == "team":
        raise BraidError(f"{where}: {line.label} is the person's — set it in .braid/local.ini or ~/.config/braid/config.ini")
    if line.label == "profile" and kind != "local":
        raise BraidError(f"{where}: profile is chosen in .braid/local.ini, the person's file for this repository")
    if line.label in MACHINE_KEYS and kind == "profile":
        raise BraidError(f"{where}: {line.label} belongs to this machine — a profile cannot set it")

    if not re.fullmatch(spec.pattern, line.value):
        raise BraidError(f"{where}: {line.label} = {line.value} — expected {spec.expected}")


def _profile(braid: Path, choice: Line) -> dict[str, Line]:
    path = braid / "profiles" / f"{choice.value}.ini"
    if not path.is_file():
        raise BraidError(f"{choice.where()}: no profile '{choice.value}' — {shown(path)} does not exist")
    return _read(path, "profile")


def _own(lines: dict[str, Line], label: str) -> Optional[Line]:
    seat, _, key = label.rpartition(".")
    # A top-level agent covers every seat of its own file.
    if key == "agent" and seat in SEATS:
        return lines.get(label) or lines.get("agent")
    return lines.get(label)
