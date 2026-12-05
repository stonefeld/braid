import re
import unittest
from pathlib import Path

from braid.cli import COMMANDS
from braid.domain.config import KEYS

ROOT = Path(__file__).resolve().parents[1]
# The ADRs record what was rejected and docs/specs/ what was planned; every other document says what braid is.
DOCUMENTS = ("README.md", "CONTRIBUTING.md", "AGENTS.md", "GLOSSARY.md", "docs/*.md", "skills/*/SKILL.md")
# Upgrading from the shell engine names what it had, so it is the one document exempt from the next three.
FROM_SHELL = "docs/upgrading.md"
# What the shell engine had and the Python one does not.
GONE = (
    "braid.sh",
    "DESIGN.md",
    "lib/",
    "worker-rules.md",
    "finish.sh",
    "test/e2e.sh",
    "test/compat.sh",
    "braid_provision",
    "braid_verify",
    "braid_teardown",
    "docs/reference",
    "~/.config/braid/config\n",
    "`generic`",
    "--merged",
    "--agents",
    "roadmap/",
)
INLINE = re.compile(r"`braid ([a-z][a-z-]*)")
IN_BLOCK = re.compile(r"^braid ([a-z][a-z-]*)", re.MULTILINE)
BLOCK = re.compile(r"^(?:```|~~~)\w*\n(.*?)^(?:```|~~~)$", re.MULTILINE | re.DOTALL)
ENVIRONMENT = re.compile(r"\bBRAID_[A-Z_]+")
INI = re.compile(r"^```ini\n(.*?)^```$", re.MULTILINE | re.DOTALL)


class TestDocs(unittest.TestCase):
    def test_no_document_names_what_braid_no_longer_has(self) -> None:
        for name, text in _documents(FROM_SHELL):
            for old in GONE:
                with self.subTest(name, old=old):
                    self.assertNotIn(old, text)

    def test_every_command_a_document_names_exists(self) -> None:
        for name, text in _documents(FROM_SHELL):
            with self.subTest(name):
                named = set(INLINE.findall(text) + [name for block in BLOCK.findall(text) for name in IN_BLOCK.findall(block)])
                self.assertEqual(named - {*COMMANDS, "help"}, set())

    def test_every_variable_a_document_names_is_one_braid_sets(self) -> None:
        engine = "\n".join(path.read_text(encoding="utf-8") for top in ("braid", "plugins") for path in (ROOT / top).rglob("*.py"))
        known = set(ENVIRONMENT.findall(engine))
        for name, text in _documents(FROM_SHELL):
            with self.subTest(name):
                self.assertEqual(set(ENVIRONMENT.findall(text)) - known, set())

    def test_every_key_in_an_ini_example_is_one_braid_reads(self) -> None:
        for name, text in _documents():
            for block in INI.findall(text):
                section = ""
                for line in block.splitlines():
                    line = re.sub(r"(^|\s)[#;].*", "", line).strip()
                    header = re.fullmatch(r"\[(.*)\]", line)
                    if header:
                        section = header[1]
                    elif "=" in line:
                        key = line.partition("=")[0].strip()
                        with self.subTest(name, key=key):
                            self.assertIn(f"{section}.{key}" if section else key, KEYS)

    def test_every_document_is_checked(self) -> None:
        self.assertGreaterEqual(len(_documents()), 10)


def _documents(*exempt: str) -> list[tuple[str, str]]:
    paths = sorted({path for pattern in DOCUMENTS for path in ROOT.glob(pattern)})
    found: list[tuple[str, str]] = []
    for path in paths:
        name = str(path.relative_to(ROOT))
        if name not in exempt:
            found.append((name, path.read_text(encoding="utf-8")))
    return found
