```braid
complexity: high
setup: no
blocked-by: 09-workers-and-hooks
```

# `braid gate`, `braid land`, `braid reap`

Builds on #09-workers-and-hooks.

## What to build

- `braid gate`: run the `gate` hook. No hook: refuse, saying to write one, even one that exits 0 (ADR 0004).
- `braid land <slice>`: rebase the worker onto its feature branch and fast-forward; then the gate. Refuses: a worker not stopped (`stale` is not stopped); a worker whose base is not the branch checked out, unless `--force`; with `review = required`, a worker without `verdict: land` in its `.braid/run/review.md`. `--continue` and `--abort` for a conflict. Marks the slice landed at `refs/braid/landed/<feature>/<id>`.
- A red gate prints how to undo exactly this landing (the head saved before it), however many commits it brought.
- `braid reap <slice>`: launcher `forget` in the right order for launchers that own the worktree, worktree and branch removed, the agent's `archive` called, the report kept under the feature. `--force` on a landed worker still records it as landed.

Ports `test/e2e.sh`: "the gate", "integrating", "a gate that goes red", "reaping".

## Done when

Those scenarios pass.

Old bugs fixed here: the landed marker had no feature in it, so a later feature's slice `01` read as done; `land` rebased onto the branch you stood on; the red-gate hint undid one commit; `reap --force` recorded nothing; a `stale` worker in a long build could be landed or reaped.
