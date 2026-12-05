---
date: 2026-12-04
---

# Configuration has two owners and no defaults

Every value in effect is written in a file — `braid config` names it — and every key has one owner. The team owns how the repository works in `.braid/config.ini`; the person owns how they work (agent, model, effort and skill per seat, workers, launcher) in `~/.config/braid/config.ini`, overridden per repository by `.braid/local.ini`, which git ignores. A key in the wrong owner's file is an error, and environment variables configure nothing.

## Consequences

- A team shares a way of working as a profile in `.braid/profiles/`, which `local.ini` chooses and overrides; a profile offers personal values and never imposes them.
