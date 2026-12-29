# Upgrading

```
braid upgrade                 the latest release
braid upgrade --ref v1.0.0    a tag or a branch
braid upgrade --from ~/braid  a checkout on this machine
```

`braid upgrade` replaces braid's own files, copying aside any you edited in place first
and saying where; a change meant to last is a fork instead (`braid plugin fork`, see
[plugins](plugins.md)). The braid just installed then migrates your configuration —
`~/.config/braid/config.ini` and the `.braid/config.ini` of the repository you stand in —
to its schema, printing the diff of what it rewrote, and tests every plugin of yours on
the new version. `braid upgrade --migrate` runs that migration alone, in another
repository.

Each configuration file names its schema with `schema = N`; one written without it is at
schema 1. braid refuses a schema it cannot migrate from. Each section below is one
schema: what it is, and what a person or a team does by hand to reach it.

## Schema 1 — braid 1.0

The first schema, and the first engine written in Python. The shell engine before it,
braid 0.x, was configured by a `braid.sh` at the root of the repository, and no
migration rewrites that file: its hooks are shell functions and its values were the
team's and the person's at once. Move it by hand, then delete it.

**Run `braid init`** in the repository. It writes `.braid/config.ini` for the team,
`~/.config/braid/config.ini` for you, and `.braid/hooks/`.

**The values** each go to one owner ([configuration](configuration.md)):

| braid 0.x | schema 1 |
|---|---|
| `BRAID_SLICE_SOURCE` | `source` in `.braid/config.ini`; the `files` source reads `<folder>/<feature>/`, the folder named under `[source]` |
| `BRAID_AGENTS` | gone: the person chooses `agent`, and a team offers its way of working as a profile in `.braid/profiles/` |
| `BRAID_AGENT`, `BRAID_AGENT_DESIGN`, `BRAID_AGENT_ORCHESTRATE`, `BRAID_AGENT_WORK` | `agent`, and `agent` under `[design]`, `[orchestrate]`, `[work]` in the person's file |
| `BRAID_MODEL_*`, `BRAID_EFFORT_*` | `model` and `effort` under the seat's section — `[design]`, `[orchestrate]` — or the complexity's — `[low]`, `[standard]`, `[high]` |
| `BRAID_MAX_WORKERS`, `BRAID_LAUNCHER` | `max_workers` and `launcher` in `~/.config/braid/config.ini` |
| `BRAID_DESIGN_STEPS` | `skill` under `[design]` |
| `BRAID_GENERIC_CMD` | an agent plugin: `braid plugin new agent <name>` |
| `~/.config/braid/config` | `~/.config/braid/config.ini`, as INI |
| environment variables | nothing: braid reads no configuration from the environment |

**The hooks** become executables in `.braid/hooks/` that read the
[environment](hooks.md) instead of positional arguments; `braid learn` writes them from
what the repository is.

| braid 0.x | schema 1 |
|---|---|
| `braid_provision` | `setup`, with `BRAID_WORKTREE`, `BRAID_WORKER_KEY`, `BRAID_BASE`, `BRAID_NEEDS_SETUP` |
| `braid_verify` | `gate`, required before anything lands |
| `braid_teardown` | `teardown` |
| `braid_teardown_feature` | `teardown-feature` |

**`docs/worker-rules.md`** is no longer read: workers read the repository's `AGENTS.md`
or `CLAUDE.md` themselves. Move its rules there.

**The commands** that changed: `braid next` is `braid status`, `braid verify`
is `braid gate`, `braid integrate` is `braid land`, and `braid reap --merged` is gone.
Slices that finished on braid 0.x are not known to braid 1.0; finish a feature on the
engine that started it.

**What is gone** on purpose: a worker's branch is `worker/<feature>/<slice>`, never a
readable name; a command that starts or changes work takes the feature as an argument,
while `braid status` and `braid wait` know it from the branch they stand on; `braid
wave` takes a wave, never a slice — `braid spawn <feature> <slice>` does; a slice
blocked by a slice of another feature is an error; `--` no longer ends the flags; and
`braid doctor` no longer asks the slice source whether it answers, which `braid plan
--check` does (ADR 0006).
