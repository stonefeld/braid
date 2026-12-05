```braid
complexity: standard
setup: no
blocked-by: 03-plugin-system
```

# The launchers

Builds on the `Launcher` base class of #03-plugin-system.

## What to build

`plugins/launcher/{orca,tmux,herdr,detached}/`, ported from `lib/launchers/`: `available` (a probe, never a version check), `launch(worktree, title, command)`, and the optional `forget`, `owns_worktree`, `headless`, and `send(worktree, text)` — typing into a running worker's terminal — for orca and tmux.

Which launcher runs is the person's `launcher` key; `init` (#14-init-learn-doctor) writes the first available in the order orca, herdr, tmux, detached.

Keep: orca's CLI resolution (on Linux, bare `orca` is the screen reader).

Ports `test/e2e.sh`: "a launcher that owns the worktree".

## Done when

Each launcher passes its contract tests against a stub of its CLI.

Old bug fixed here: tmux's `kill-session -t agent-02-api` matched by prefix and could kill `agent-02-api-tests`; targets are exact (`=title`).
