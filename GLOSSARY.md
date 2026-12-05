# braid

braid runs coding agents in parallel on one feature, each in its own worktree, and weaves their work into one branch.

## Work

**Feature**:
A unit of work large enough to be cut into slices, with a branch of its own that its slices land on.

**Slice**:
One piece of a feature that a single worker can build alone. A work order: deleted when its feature lands.
_Avoid_: ticket, task, issue (an issue may hold a slice; it is not the concept)

**Source**:
Where a feature's slices live — files, issues, another tracker.
_Avoid_: tracker, backend

**Plan**:
The order a feature's slices can be built in, derived from what each slice is blocked by.
_Avoid_: schedule

**Wave**:
The slices of a plan that can be built at the same time, launched together.

## People and agents

**Agent**:
A coding agent CLI braid can run, such as claude or codex.
_Avoid_: adapter, model

**Seat**:
A role an agent is given, with its own model and effort: design, orchestrate, work.
_Avoid_: role, tier

**Worker**:
An agent in the work seat, building one slice in its own worktree.

**Orchestrator**:
An agent in the orchestrate seat, launching waves and landing what workers built.

**Launcher**:
Where a worker runs so a person can watch it: a terminal multiplexer or an agent development environment.
_Avoid_: ADE (orca is one; tmux is not), backend

## Landing

**Gate**:
The project's own check that a branch is sound, run before work lands.
_Avoid_: verify, CI

**Review**:
A reading of one worker's diff against its slice, before it lands.

**Audit**:
A reading of a whole feature against its design, once every slice has landed.
_Avoid_: final review

**Land**:
To put a worker's finished commits on its feature branch, on top of what is already there.
_Avoid_: integrate, merge

**Reap**:
To tear down a worker whose work has landed: its worktree, its branch and its session.

## Extending braid

**Plugin**:
An implementation of one kind braid can be extended with — an agent, a launcher, a source of slices — found in the repository, this machine's configuration or braid itself.
_Avoid_: adapter, extension

**Profile**:
A way of working with one agent that a repository offers its people — agent, models, efforts, skills — chosen, never imposed.
_Avoid_: preset, default

**Hook**:
An executable a repository provides for one moment of a worker's life, such as setup or the gate. Describes the repository; not a plugin.
