```braid
complexity: standard
setup: no
blocked-by: 16-skills, 17-parity-with-the-old-engine
```

# The old engine removed, the documents rewritten

Builds on #16-skills and #17-parity-with-the-old-engine.

## What to build

- Delete `lib/`, the shell suites, `DESIGN.md`, `lib/templates/braid.sh`, `lib/learn.md`.
- `AGENTS.md`: only what no test can check.
- `README.md`: what braid is, installing, a first feature, where the documentation is — short, in the shape of the owner's other repositories.
- `docs/plugins.md` (each kind, from the base classes), `docs/worker-contract.md` updated to `.braid/run/`, `docs/hooks.md` (the environment a hook receives), `docs/upgrading.md` (one section per schema).
- `CONTRIBUTING.md`: pull requests into main with CI required, conventional commits, releases by release-please; its configuration and workflow.
- `VERSION` 1.0.0.
- No command imports another: what `wave` takes from `spawn`, `wait` from `status`, and `land` and `reap` from `gate` moves into `braid/domain/`, and a test in `test_rules.py` keeps it so.

## Done when

`./test.sh` is green with only the new suites, and no document names a command, key or file braid no longer has (a test greps for the old ones).
