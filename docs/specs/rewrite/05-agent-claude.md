```braid
complexity: standard
setup: no
blocked-by: 03-plugin-system
```

# The claude agent plugin, with its hooks

Builds on the `Agent` base class of #03-plugin-system.

## What to build

`plugins/agent/claude/`: the command line for a seat (model, effort, the worktree, the prompt), its model catalog (the aliases `opus`, `sonnet`, `haiku`, `fable` — they never age), how a skill is invoked (`/`), and its hooks — `worker_session`, `worker_stop`, `guard_remote` — moved here from `lib/hooks/`, with their tests, and registered in Claude Code's settings by the plugin rather than by the engine.

An effort is sent only when configured; nothing in the plugin chooses one.

Ports `test/e2e.sh`: "the two halves of an agent CLI" (claude parts), "the hooks", "house rules, appended rather than copied", "the remote, for an agent that cannot be hooked". Also `lib/hooks/test_guard_remote.py`.

## Done when

Those scenarios pass, and `braid plugin test agent claude` is green.

Old bugs fixed here: the hooks read a custom branch prefix from an environment tmux and orca do not pass on; the guard test's helper turned a crash into "allow".
