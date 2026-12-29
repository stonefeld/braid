---
date: 2026-12-29
---

# A branch knows its feature

A feature has a branch of its own, so standing on it is enough to say which feature is meant: `braid plan`, `spawn`, `wave` and `orchestrate` write it as `branch.<name>.braid-feature` in the repository's git configuration, and `braid status` and `braid wait` read it. This reverses 1.0's rule that no command remembers a feature, which made a person look up an issue number to ask where they were. Only the feature is written down; where it stands is still derived each time from the slices, the workers and git.

## Considered Options

- **The branch's name is the feature's**: a GitHub feature is an issue number, which no one names a branch after.
- **A file in `.braid/run/`**: it belongs to the worktree and outlives the branch checked out in it, so after a checkout it names the wrong feature; git's section for a branch is renamed and deleted with it.

## Consequences

- A command that starts or changes work still takes the feature as an argument, so none acts on a feature nobody named.
- `main` and `master` are no feature's: there, `status` and `wait` cover every worker.
