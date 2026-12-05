# Hooks

braid knows git, agents and launchers, and nothing about the project's tools
([ADR 0002](adr/0002-braid-knows-no-tool-of-the-project.md)). What a repository needs
around a worker — a database, a port, its dependencies installed, its tests run — is a
hook: an executable in `.braid/hooks/`, committed, in any language its shebang names.
`braid learn` opens an agent that explores the repository and writes them.

A hook is found by its name with any extension, `gate` or `gate.sh` alike; two with the
same name is an error, and so is one that is not executable. A missing hook is a step
that does not exist, except `gate`: nothing lands without one, and a repository with
nothing to check writes one that exits 0
([ADR 0004](adr/0004-landing-needs-a-gate.md)). `braid doctor` lists what it finds.

## When each one runs

| Hook | Run by | In | Exits non-zero |
|---|---|---|---|
| `setup` | `braid spawn` and `braid wave`, before the agent starts | the new worker's worktree | `teardown` runs, the worktree and branch are removed, and the command fails: run it again once the hook is fixed |
| `gate` | `braid land` after each fast-forward, `braid gate`, `braid reap --feature` | the checkout of the feature branch, or the worktree `braid gate` is run in | the landing is reported red, with the one command that undoes it |
| `teardown` | `braid reap`, and a `setup` that failed | the worker's worktree | said, and the reap goes on: undo by hand what it did not |
| `teardown-feature` | `braid reap --feature`, after every worker is reaped | the checkout of the feature branch | said, and the feature is still closed |

Every hook is taken from the checkout of the feature branch, so a hook that a feature
adds or changes governs that feature's own workers. Its output goes to
`.braid/run/logs/<hook>.log` in the directory it ran in; when that directory is about to
be removed, braid copies the log out first and says where.
stdin is closed: a hook that asks a question gets no answer.

## The environment

A hook inherits the environment braid was run with, plus:

| Variable | Set for | Value |
|---|---|---|
| `BRAID_WORKTREE` | every hook | the directory the hook is about: the worker's worktree, or the checkout the gate runs on |
| `BRAID_FEATURE` | worker hooks, `teardown-feature`, the gate of `reap --feature` | the feature's name |
| `BRAID_SLICE` | worker hooks | the slice's id |
| `BRAID_BASE` | worker hooks | the branch the worker was cut from: the feature branch |
| `BRAID_BASE_SHA` | worker hooks | the commit it was cut from |
| `BRAID_WORKER_KEY` | worker hooks | short, unique on this machine and safe unquoted: a name for the worker's database, container or port |
| `BRAID_NEEDS_SETUP` | worker hooks | `yes` when the slice's braid block says `setup: yes`, else `no` |

Worker hooks are `setup`, `teardown`, and `gate` when `braid gate` is run inside a
worker's worktree, so the gate checks against what that worker's setup provisioned.

## An example

```sh
#!/bin/sh
# .braid/hooks/setup: a database of the worker's own, named after it
set -eu
createdb "$BRAID_WORKER_KEY"
printf 'DATABASE_URL=postgres:///%s\n' "$BRAID_WORKER_KEY" >"$BRAID_WORKTREE/.env"
[ "$BRAID_NEEDS_SETUP" = no ] || make -C "$BRAID_WORKTREE" seed
```

```sh
#!/bin/sh
# .braid/hooks/teardown: what setup made outside the worktree
dropdb --if-exists "$BRAID_WORKER_KEY"
```
