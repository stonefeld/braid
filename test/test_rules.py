import ast
import re
import tokenize
import unittest
from collections.abc import Iterator
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROOTS = ("braid", "plugins", "test", "bin")
ENGINE = ("braid", "plugins")
FIRST_PARTY = {"braid", "test"}
# The top-level modules of Python 3.9 that newer versions still ship.
STDLIB = set(
    """
    __future__ abc antigravity argparse array ast asyncio atexit base64 bdb binascii bisect
    builtins bz2 cProfile calendar cmath cmd code codecs codeop collections colorsys
    compileall concurrent configparser contextlib contextvars copy copyreg csv ctypes
    curses dataclasses datetime dbm decimal difflib dis doctest email encodings
    ensurepip enum errno faulthandler fcntl filecmp fileinput fnmatch fractions ftplib
    functools gc genericpath getopt getpass gettext glob graphlib grp gzip hashlib heapq
    hmac html http imaplib importlib inspect io ipaddress itertools json keyword
    linecache locale logging lzma mailbox marshal math mimetypes mmap modulefinder
    msvcrt multiprocessing netrc nt ntpath nturl2path numbers opcode operator optparse
    os pathlib pdb pickle pickletools pkgutil platform plistlib poplib posix posixpath
    pprint profile pstats pty pwd py_compile pyclbr pydoc pydoc_data pyexpat queue
    quopri random re readline reprlib resource rlcompleter runpy sched secrets select
    selectors shelve shlex shutil signal site smtplib socket socketserver sqlite3 ssl
    stat statistics string stringprep struct subprocess symtable sys sysconfig syslog
    tabnanny tarfile tempfile termios textwrap this threading time timeit tkinter token
    tokenize trace traceback tracemalloc tty turtle turtledemo types typing unicodedata
    unittest urllib uuid venv warnings wave weakref webbrowser winreg winsound wsgiref
    xml xmlrpc zipapp zipfile zipimport zlib zoneinfo
""".split()
)


def ours(roots: tuple[str, ...] = ROOTS) -> Iterator[tuple[str, Path]]:
    for top in roots:
        for path in sorted((ROOT / top).rglob("*")):
            name = str(path.relative_to(ROOT))
            if path.is_file() and "__pycache__" not in path.parts:
                yield name, path


def python(roots: tuple[str, ...] = ROOTS) -> list[tuple[str, Path]]:
    return [(name, path) for name, path in ours(roots) if path.suffix == ".py"]


def is_shell(path: Path) -> bool:
    with path.open("rb") as f:
        first = f.readline()
    return path.suffix == ".sh" or (first.startswith(b"#!") and first.rstrip().endswith(b"sh"))


def comment_lines(path: Path) -> list[int]:
    if path.suffix == ".py":
        with path.open("rb") as f:
            return [t.start[0] for t in tokenize.tokenize(f.readline) if t.type == tokenize.COMMENT]
    lines = path.read_text().splitlines()
    return [n for n, line in enumerate(lines, 1) if line.lstrip().startswith("#") and not (n == 1 and line.startswith("#!"))]


def nodes(path: Path) -> Iterator[ast.AST]:
    return ast.walk(ast.parse(path.read_text(), str(path)))


class Rules(unittest.TestCase):
    def test_every_python_file_parses_as_3_9(self) -> None:
        for path in ROOT.rglob("*.py"):
            if not {".git", ".braid"} & set(path.relative_to(ROOT).parts):
                with self.subTest(str(path.relative_to(ROOT))):
                    ast.parse(path.read_text(), str(path), feature_version=(3, 9))

    def test_imports_are_standard_library(self) -> None:
        for name, path in python():
            for node in nodes(path):
                modules = [a.name for a in node.names] if isinstance(node, ast.Import) else []
                if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    modules = [node.module]
                for module in modules:
                    with self.subTest(name, module=module):
                        self.assertIn(module.split(".")[0], STDLIB | FIRST_PARTY)

    def test_every_process_goes_through_run_and_every_printed_line_through_ui(self) -> None:
        doors = {"subprocess": "braid/run.py", "print": "braid/ui.py"}
        for name, path in python(ENGINE):
            for node in nodes(path):
                used = ""
                if isinstance(node, ast.Import) and any(a.name == "subprocess" for a in node.names):
                    used = "subprocess"
                if isinstance(node, ast.ImportFrom) and node.module == "subprocess":
                    used = "subprocess"
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "print":
                    used = "print"
                if used:
                    with self.subTest(name, used=used):
                        self.assertEqual(name, doors[used])

    def test_comments_are_two_lines_at_most(self) -> None:
        for name, path in ours():
            if path.suffix == ".py" or is_shell(path):
                lines = comment_lines(path)
                for a, c in zip(lines, lines[2:]):
                    with self.subTest(name, line=a):
                        self.assertNotEqual(c - a, 2, "a comment longer than two lines")

    def test_no_module_docstrings(self) -> None:
        for name, path in python():
            with self.subTest(name):
                self.assertIsNone(ast.get_docstring(ast.parse(path.read_text())))

    # Renderers disagree about a backtick fence inside a backtick fence, so the outer one is tildes.
    def test_every_code_fence_in_every_document_opens_and_closes(self) -> None:
        for path in sorted(ROOT.rglob("*.md")):
            if {".git", ".braid"} & set(path.relative_to(ROOT).parts):
                continue
            open_fences: list[str] = []
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                fence = re.match(r"(`{3,}|~{3,})(.*)$", line)
                where = f"{path.relative_to(ROOT)}:{number}"
                if not fence:
                    continue
                if open_fences and fence[1][0] == open_fences[-1][0] and len(fence[1]) >= len(open_fences[-1]):
                    self.assertEqual(fence[2].strip(), "", f"{where}: text after a closing fence")
                    open_fences.pop()
                else:
                    self.assertFalse(open_fences and fence[1][0] == "`" == open_fences[-1][0], f"{where}: a backtick fence inside a backtick fence")
                    open_fences.append(fence[1])
            self.assertEqual(open_fences, [], f"{path.relative_to(ROOT)}: a code fence never closed")

    # What two commands share lives in braid/domain/; braid/cli.py is the one importer.
    def test_no_command_imports_another(self) -> None:
        commands = {path.stem for path in (ROOT / "braid" / "commands").glob("*.py")} - {"__init__"}
        for name in sorted(commands):
            path = ROOT / "braid" / "commands" / f"{name}.py"
            for node in nodes(path):
                imported: list[str] = []
                if isinstance(node, ast.ImportFrom) and node.module == "braid.commands":
                    imported = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("braid.commands."):
                    imported = [node.module.split(".")[2]]
                elif isinstance(node, ast.Import):
                    imported = [a.name.split(".")[2] for a in node.names if a.name.startswith("braid.commands.")]
                with self.subTest(name):
                    self.assertFalse(commands & set(imported), f"braid/commands/{name}.py imports {sorted(commands & set(imported))}")

    def test_ci_runs_every_check_on_macos_and_linux_with_3_9(self) -> None:
        workflows = "\n".join(p.read_text() for p in (ROOT / ".github" / "workflows").glob("*.y*ml"))
        for target in ("format", "lint", "types", "shellcheck", "test"):
            self.assertRegex(workflows, rf"run: make {target}\n")
        self.assertRegex(workflows, r"python-version:\s*[\"']?3\.9[\"']?\s")
        # The interpreter the tests run on is asserted, not assumed.
        self.assertIn("sys.version_info[:2] == (3, 9)", workflows)
        self.assertRegex(workflows, r"os: \[.*ubuntu-.*macos-.*\]|os: \[.*macos-.*ubuntu-.*\]")
