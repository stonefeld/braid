import os
import time
from pathlib import Path
from typing import Optional
from unittest import mock

from braid.plugins.contract import check
from test.builtin.launcher.stubbed import COMMAND, Stubbed, launcher


class Detached(Stubbed):
    def setUp(self) -> None:
        super().setUp()
        # The one launcher that runs a real shell: it needs bash, nohup and sleep from the system.
        env = mock.patch.dict(os.environ, {"PATH": f"{self.bin}:/usr/bin:/bin"})
        env.start()
        self.addCleanup(env.stop)
        self.plugin = launcher("detached")()

    def test_keeps_the_launcher_contract(self) -> None:
        self.assertEqual(check("launcher", launcher("detached")), [])

    def test_always_available_and_headless(self) -> None:
        self.assertEqual((self.plugin.available(), self.plugin.headless, self.plugin.owns_worktree), (True, True, False))

    def test_launch_returns_at_once_and_logs_to_the_session_log(self) -> None:
        self.stub("agent")
        script = self.bin / "agent"
        script.write_text('#!/bin/sh\nsleep 1\necho "ran in $(pwd): $*"\n')
        started = time.monotonic()
        self.plugin.launch(self.worktree, "agent-02-api", COMMAND)
        self.assertLess(time.monotonic() - started, 1)

        log = self.worktree / ".braid" / "run" / "session.log"
        self.assertEqual(self.wait_for(log, "ran in"), f'ran in {self.worktree}: --flag it\'s "$HOME"\n')

    # agents.sh: "a prompt that is not ASCII" — every agent's command reaches its CLI through this shell.
    def test_a_prompt_that_is_not_ascii_arrives_byte_for_byte(self) -> None:
        spoken = "Implementá el alta — “usuarios” y contraseñas…\nsecond line, with a 'quote' and a $dollar"
        said = self.worktree / "said"
        (self.bin / "agent").write_text(f"#!/bin/sh\nprintf '%s' \"$1\" > {said}\necho said\n")
        (self.bin / "agent").chmod(0o755)
        with mock.patch.dict(os.environ, {"LC_ALL": "en_US.UTF-8"}):
            self.plugin.launch(self.worktree, "agent-02-api", ["agent", spoken])
        self.wait_for(self.worktree / ".braid" / "run" / "session.log", "said")
        self.assertEqual(said.read_bytes(), spoken.encode())

    def wait_for(self, log: Path, text: str) -> Optional[str]:
        for _ in range(100):
            if log.exists() and text in log.read_text():
                return log.read_text()
            time.sleep(0.05)
        return log.read_text() if log.exists() else None
