import ast
import io
import re
import tokenize
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROOTS = ("braid", "plugins", "test", "bin")
ENGINE = ("braid", "plugins")
FIRST_PARTY = {"braid", "test"}
# The shell engine's suites, the reference until it is deleted; each must still exist, so the list cannot go stale.
OLD_ENGINE = {
    "test/agents.sh", "test/compat.sh", "test/e2e.sh", "test/schedule.sh", "test/slice.sh",
    "test/ask.py", "test/codex_session.py", "test/multibyte.py",
}
# The top-level modules of Python 3.9 that newer versions still ship.
STDLIB = set("""
    abc antigravity argparse array ast asyncio atexit base64 bdb binascii bisect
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
""".split())


def ours(roots=ROOTS):
    for top in roots:
        for path in sorted((ROOT / top).rglob("*")):
            name = str(path.relative_to(ROOT))
            if path.is_file() and "__pycache__" not in path.parts and name not in OLD_ENGINE:
                yield name, path


def python(roots=ROOTS):
    return [(name, path) for name, path in ours(roots) if path.suffix == ".py"]


def is_shell(path):
    with path.open("rb") as f:
        first = f.readline()
    return path.suffix == ".sh" or (first.startswith(b"#!") and first.rstrip().endswith(b"sh"))


def comment_lines(path):
    if path.suffix == ".py":
        with path.open("rb") as f:
            return [t.start[0] for t in tokenize.tokenize(f.readline) if t.type == tokenize.COMMENT]
    lines = path.read_text().splitlines()
    return [n for n, line in enumerate(lines, 1) if line.lstrip().startswith("#") and not (n == 1 and line.startswith("#!"))]


def nodes(path):
    return ast.walk(ast.parse(path.read_text(), str(path)))


def dotted(node):
    if isinstance(node, ast.Attribute):
        return f"{dotted(node.value)}.{node.attr}"
    return node.id if isinstance(node, ast.Name) else ""


class Rules(unittest.TestCase):
    def test_every_python_file_parses_as_3_9(self):
        for path in ROOT.rglob("*.py"):
            if not {".git", ".braid"} & set(path.relative_to(ROOT).parts):
                with self.subTest(str(path.relative_to(ROOT))):
                    ast.parse(path.read_text(), str(path), feature_version=(3, 9))

    def test_imports_are_standard_library(self):
        for name, path in python():
            for node in nodes(path):
                modules = [a.name for a in node.names] if isinstance(node, ast.Import) else []
                if isinstance(node, ast.ImportFrom) and node.level == 0:
                    modules = [node.module]
                for module in modules:
                    with self.subTest(name, module=module):
                        self.assertIn(module.split(".")[0], STDLIB | FIRST_PARTY)

    def test_comments_are_two_lines_at_most(self):
        for name, path in ours():
            if path.suffix == ".py" or is_shell(path):
                lines = comment_lines(path)
                for a, b, c in zip(lines, lines[1:], lines[2:]):
                    with self.subTest(name, line=a):
                        self.assertNotEqual(c - a, 2, "a comment longer than two lines")

    def test_no_module_docstrings(self):
        for name, path in python():
            with self.subTest(name):
                self.assertIsNone(ast.get_docstring(ast.parse(path.read_text())))

    def test_the_engine_never_reaches_the_real_home(self):
        for name, path in python(ENGINE):
            for node in nodes(path):
                found = dotted(node) if isinstance(node, ast.Attribute) else ""
                if isinstance(node, (ast.Import, ast.ImportFrom)):
                    found = " ".join([getattr(node, "module", None) or ""] + [a.name for a in node.names])
                with self.subTest(name, line=getattr(node, "lineno", 0)):
                    self.assertNotRegex(found, r"\bpwd\b|getpw|expanduser|Path\.home$", "read os.environ['HOME']")

    def test_only_run_py_starts_a_process(self):
        for name, path in python(ENGINE):
            if name != "braid/run.py":
                for node in nodes(path):
                    found = dotted(node) if isinstance(node, ast.Attribute) else ""
                    if isinstance(node, (ast.Import, ast.ImportFrom)):
                        found = " ".join([getattr(node, "module", None) or ""] + [a.name for a in node.names])
                    with self.subTest(name, line=getattr(node, "lineno", 0)):
                        self.assertNotRegex(found, r"\b(subprocess|pty)\b|^os\.(system|popen|exec|spawn|fork|posix_spawn)")

    def test_only_ui_py_prints(self):
        for name, path in python(ENGINE):
            if name != "braid/ui.py":
                for node in nodes(path):
                    found = dotted(node.func) if isinstance(node, ast.Call) else dotted(node)
                    with self.subTest(name, line=getattr(node, "lineno", 0)):
                        self.assertNotRegex(found, r"^print$|^sys\.(__)?std(out|err)")

    def test_old_engine_exemptions_exist(self):
        for name in OLD_ENGINE:
            self.assertTrue((ROOT / name).exists(), f"{name} is gone; drop it from OLD_ENGINE")

    def test_ci_runs_the_suite_on_macos_and_linux_with_3_9(self):
        workflows = "\n".join(p.read_text() for p in (ROOT / ".github" / "workflows").glob("*.y*ml"))
        self.assertRegex(workflows, r"run: \./test\.sh\n")
        self.assertRegex(workflows, r"python-version:\s*[\"']?3\.9[\"']?\s")
        self.assertRegex(workflows, r"os: \[.*ubuntu-.*macos-.*\]|os: \[.*macos-.*ubuntu-.*\]")
