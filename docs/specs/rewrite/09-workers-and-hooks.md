```braid
complexity: high
setup: no
blocked-by: 02-configuration, 03-plugin-system, 04-slices-sources-and-plan
```

# A worker: its worktree, its hooks, its state, and `braid spawn`

Builds on #02-configuration, #03-plugin-system and #04-slices-sources-and-plan.

## What to build

- `braid spawn <feature> <slice>`: branch and worktree from the feature branch, the `setup` hook, the agent's command through the launcher, all resolved from the person's seat configuration.
- Hooks (ADR 0002): one executable per name in `.braid/hooks/` (`setup`, `gate`, `teardown`, `teardown-feature`, any extension); two with the same name, or one not executable, is an error with the fix. Run with `BRAID_WORKTREE`, `BRAID_FEATURE`, `BRAID_SLICE`, `BRAID_BASE`, `BRAID_BASE_SHA`, `BRAID_WORKER_KEY` (short, unique, safe as a database name), `BRAID_NEEDS_SETUP`; output to `.braid/run/logs/<hook>.log`. A missing hook means the step does not exist — except `gate` (#11-gate-land-reap).
- The worker protocol in the worktree's `.braid/run/`: `status`, `report.md`, `finish` (what a worker runs at the end), and `ask.md`, which puts the worker in the `asking` state.
- The worker's state, derived from disk and git: `working`, `asking`, `done`, `done-no-report`, `dirty`, `stale`, with the agent's own turns outranking an older status when the plugin reads them.

Ports `test/e2e.sh`: "a repository with nothing in it", "what a worker's own run leaves behind", "workers finish", "braid's scratch space, forced into a branch", "the branch you stand on is where the instructions live", "where the guidance used to stop".

## Done when

Those scenarios pass with a stub agent and the `detached` launcher.
