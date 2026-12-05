# braid 1.0: the engine rewritten in Python

braid keeps its concept — a feature cut into slices, built by waves of workers in their own worktrees, watched in a launcher, landed on the feature branch — and is rebuilt around it so that someone opening the repository understands what they see, and so that agents, launchers and sources of slices are added without touching the engine.

The decisions are in `docs/adr/0001`–`0007` and the vocabulary in `GLOSSARY.md`; a slice that contradicts either is wrong, not them.

## The shape

```
bin/braid                a few lines of shell: find python3, run the package
braid/                   the engine
  cli.py                 the command table, help, and dispatch
  commands/              one module per command
  domain/                feature, slice, plan, worker, seat, config, the repository
  plugins/               base classes, the loader, the contract tests, the templates
  run.py                 every process braid starts goes through here
  ui.py                  every line braid prints goes through here
plugins/builtin/         agent/{claude,codex,cursor-agent}, launcher/{orca,tmux,herdr,detached}, source/{files,github}, each <name>/plugin.py
skills/                  braid-design, braid-plan, braid-orchestrate, braid-review, braid-audit, braid-learn
test/                    unittest, mirroring the tree; test/scenarios/ end to end; run by ./test.sh
```

In a repository that uses braid:

```
.braid/
  config.ini      the team's: source and its [source] folder, keep_slices, review, audit, schema
  local.ini       the person's, for this repository; ignored by git
  profiles/       ways of working the team offers
  hooks/          setup, gate, teardown, teardown-feature — any executable, chosen by shebang
  plugins/        the repository's own plugins
  run/            runtime; ignored by git
```

## Commands

`init`, `learn [--machine]`, `doctor [--fix]`, `config` (read-only), `status`, `design`, `plan [--check]`, `orchestrate`, `wave`, `spawn`, `wait`, `gate`, `review`, `audit`, `land`, `reap`, `plugin list|new|fork|diff|drop|test`, `upgrade`, `version`, `help`.

## Rules for every slice

- **Test first.** A behaviour arrives with the test that failed without it. `unittest` only. Tests never touch the real `HOME`.
- **The old engine is the reference, not the code.** `lib/` and `test/e2e.sh` stay in the tree until the last slice, read-only: they say what braid does today. Each slice ports the `test/e2e.sh` sections it names as black-box tests of the new `braid`, changed only where an ADR changed the behaviour.
- **Comments**: two lines at most, only what the code cannot say; a comment that re-explains an ADR cites it instead (`# ADR 0004`).
- **`make check` green**: ruff (format and lint), basedpyright in strict mode, shellcheck, then the tests; `make fix` formats and applies ruff's fixes. Every function and test is typed; the linters run through `uvx`, pinned, and are never a dependency of braid itself.
- **Python 3.9, standard library only.** Every process through `run.py`; every printed line through `ui.py` (progress to stderr, and only on a TTY).
- **No defaults in code** (ADR 0005): a missing value is an error naming the file and key.
- **Known bugs** of the old engine are listed in the slice that rewrites their code, and fixed where their code is rewritten, each with its test.

## Out of scope

The conversation between agents beyond the `asking` state, `ask.md`, the launcher's `send` and the agent's `resume`; the terminal UI polish; native Windows; codex's orchestration habits; any `lander` other than rebase and fast-forward.

Dropped from the old engine on purpose: house rules appended to the worker contract (agents read `AGENTS.md` or `CLAUDE.md` themselves); `reap --merged`; `--` ending the flags; `wave` taking a slice number; readable branch names (a worker's branch is `worker/<feature>/<id>`); a remembered PRD pointer (the feature is an argument); a blocker outside the feature (an error); doctor asking the slice source whether it answers (`braid plan --check` does, ADR 0006); a check that cursor-agent's flags still exist. `braid spawn` by hand ignores `max_workers`: only `wave` enforces it, and a person spawning one more means it.

## Done

Every slice landed, every section of `test/e2e.sh` covered by a test of the new engine, `lib/` and the shell tests deleted, the README rewritten, released as 1.0.0.
