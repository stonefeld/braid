import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from braid.plugins.base import Launcher
from braid.plugins.loader import Found, load

ROOT = Path(__file__).resolve().parents[3]
COMMAND = ["agent", "--flag", 'it\'s "$HOME"']
# Answers with the reply whose key prefixes its arguments, and logs every call as one JSON line.
STUB = """#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
with open(os.environ["STUB_LOG"], "a") as log:
    log.write(json.dumps([os.path.basename(sys.argv[0]), *args]) + "\\n")
replies = json.load(open(os.path.join(os.path.dirname(sys.argv[0]), "replies.json")))
for key, (code, out) in replies.items():
    if " ".join(args).startswith(key):
        sys.stdout.write(out)
        sys.exit(code)
"""


def launcher(name: str) -> type[Launcher]:
    cls = load(Found("launcher", name, "braid", ROOT / "plugins" / "builtin" / "launcher" / name))
    assert issubclass(cls, Launcher)
    return cls


class Stubbed(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        (self.bin / "python3").symlink_to(sys.executable)
        self.log = self.tmp / "calls.log"
        self.worktree = self.tmp / "agent-02-api"
        (self.worktree / ".braid" / "run").mkdir(parents=True)
        self.replies: dict[str, tuple[int, str]] = {}
        env = mock.patch.dict(os.environ, {"PATH": str(self.bin), "STUB_LOG": str(self.log)})
        env.start()
        self.addCleanup(env.stop)

    def stub(self, name: str) -> None:
        (self.bin / "replies.json").write_text(json.dumps(self.replies))
        (self.bin / name).write_text(STUB)
        (self.bin / name).chmod(0o755)

    def reply(self, key: str, code: int, out: object = "") -> None:
        self.replies[key] = (code, out if isinstance(out, str) else json.dumps(out))
        (self.bin / "replies.json").write_text(json.dumps(self.replies))

    def calls(self) -> list[list[str]]:
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text().splitlines()]
