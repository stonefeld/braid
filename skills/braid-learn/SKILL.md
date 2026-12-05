---
name: braid-learn
description: Explore a repository and write the hooks braid runs in it — setup, gate, teardown, teardown-feature in .braid/hooks/; or, with --machine, choose the person's agent, model and effort for each seat. Use after `braid init`.
---

# braid-learn

Two jobs. With `--machine`, skip to the last section.

## The repository's hooks

braid knows no tool of the project: what it runs is in `.braid/hooks/`, one executable per moment, any language, chosen by its shebang. A missing hook is a step that does not exist — except `gate`, without which nothing lands.

### 1. Explore

Read the README, `AGENTS.md` or `CLAUDE.md`, the CI configuration, the build and test files (`Makefile`, `package.json`, `pyproject.toml`, ...), and any `.env` or compose file. Find out how this repository is checked, and what a fresh worktree needs before it can be checked: dependencies, generated files, a database, a port.

### 2. Write them

- `gate`: the project's own check that a branch is sound — what CI runs, locally. Exit 0 only when it passes. A repository with nothing to check gets a gate that exits 0, saying so in a comment.
- `setup`: what a new worktree needs, only if it needs anything. Give each worker its own of anything shared — a database or port named after `$BRAID_WORKER_KEY` — never the person's defaults.
- `teardown`: undoes `setup` for one worker.
- `teardown-feature`: drops what the whole feature held, if anything.

Hooks run in the worktree with `BRAID_WORKTREE`, `BRAID_FEATURE`, `BRAID_SLICE`, `BRAID_BASE`, `BRAID_BASE_SHA`, `BRAID_WORKER_KEY` and `BRAID_NEEDS_SETUP`; their output goes to `.braid/run/logs/<hook>.log`. Make each executable.

### 3. Prove them

Run `.braid/hooks/gate` here and show that it passes; run `setup` then `teardown` in a scratch worktree if you wrote them. Show the person every hook and what it does; they commit.

## --machine: the person's seats

Each seat — `design`, `orchestrate`, `work`, `review`, `audit` — has an `agent`, `model`, `effort` and `skill` in the person's `~/.config/braid/config.ini`, one section per seat; `low`, `standard` and `high` sections choose a worker's model and effort by the slice's complexity.

1. Ask which agents they have and which plans they pay for.
2. Propose, for each seat, the agent, model and effort: the strongest model for design, orchestrate and audit; cheaper ones for `low` work. `model = default` lets the CLI choose.
3. Write it once they agree, then `braid config` and `braid doctor` must show it valid, each value with the line it came from.
