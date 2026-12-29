import time
from pathlib import Path

from braid import ui
from braid.domain import worker
from braid.domain.feature import current
from braid.domain.repo import primary_checkout
from braid.errors import BraidError
from braid.run import git

summary = "block until none of this branch's workers is working, or until --timeout seconds (default 480), then exit 3"
USAGE = "usage: braid wait [<feature>] [--timeout N]"
TIMEOUT = 480
POLL = 5


def run(args: list[str]) -> int:
    timeout = TIMEOUT
    rest = list(args)
    if "--timeout" in rest:
        at = rest.index("--timeout")
        value = rest[at + 1] if at + 1 < len(rest) else ""
        if not value.isdigit():
            raise BraidError(f"--timeout takes a number of seconds — {USAGE}")
        timeout = int(value)
        del rest[at : at + 2]
    if len(rest) > 1 or any(arg.startswith("-") for arg in rest):
        raise BraidError(USAGE)
    here = Path(git("rev-parse", "--show-toplevel"))
    checkout = primary_checkout(here) or here
    feature = rest[0] if rest else current(here, worker.hired(checkout))

    # Settled is "nobody working", never "everybody done": a worker that died at launch goes stale, and is read, not waited for.
    started = time.time()
    while True:
        states = worker.states(worker.hired(checkout, feature or "*"))
        elapsed = int(time.time() - started)
        settled = not any(state == "working" for _, state in states)
        if settled or elapsed >= timeout:
            for line in worker.table(states):
                ui.result(line)
        if settled:
            return 0
        if elapsed >= timeout:
            ui.error(f"still working after {elapsed}s — run braid wait again")
            return 3
        ui.progress(f"waiting… {elapsed}s")
        time.sleep(POLL)
