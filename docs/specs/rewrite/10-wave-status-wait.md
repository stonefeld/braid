```braid
complexity: standard
setup: no
blocked-by: 09-workers-and-hooks
```

# `braid wave`, `braid status`, `braid wait`

Builds on #09-workers-and-hooks.

## What to build

- `braid wave <feature> [n] [--workers N]`: launch the wave's slices up to `max_workers` (or `--workers`), skipping slices already landed or running, refusing a wave whose blockers have not landed with the slice that is missing.
- `braid status`: every worker's state; with nothing running, what to run next and why (what `braid next` used to say).
- `braid wait`: block until the wave settles, with a timeout.

Ports `test/e2e.sh`: "a wave", "what next".

## Done when

Those scenarios pass, and `braid status` with eight workers starts no more than two processes per worker (a test counts calls through `run.py`).

Old bug fixed here: `status` forked about ninety processes for eight workers.
