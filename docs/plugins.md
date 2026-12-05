# Plugins

An agent, a launcher and a source of slices are each a plugin: a folder holding a
`plugin.py` that defines one subclass of the kind's base class, with any private files
beside it. braid's own are in [`plugins/builtin/`](../plugins/builtin); the base classes,
with every member documented, are in [`braid/plugins/base.py`](../braid/plugins/base.py),
and that file is the contract. `braid plugin new` starts one from the templates in
[`braid/plugins/templates/`](../braid/plugins/templates).

## Where braid looks

| Origin | Folder | For |
|---|---|---|
| repository | `.braid/plugins/<kind>/<name>/` | one repository, committed |
| machine | `~/.config/braid/plugins/<kind>/<name>/` | one person, every repository |
| braid | `plugins/<kind>/<name>/` in the installation | everyone |

The first one found wins, so a plugin of the repository or the machine shadows a built-in
of the same name. The folder's name is the name a configuration file uses, such as
`agent = claude` or `launcher = tmux`.

A plugin is Python 3.9 with the standard library and `braid` itself to import. Its module
sets `api = 1`, the plugin interface it is written for; braid refuses a plugin written for
another.

```
braid plugin list                       every plugin, where it comes from, what it shadows
braid plugin new agent mine             a template in ~/.config/braid/plugins/agent/mine/plugin.py
braid plugin fork launcher tmux         a copy of the built-in to change, that braid upgrade leaves alone
braid plugin diff launcher tmux         the fork against the built-in it came from
braid plugin drop launcher tmux         the machine's plugin removed, the built-in back
braid plugin test agent mine            the plugin checked against its contract
```

`braid plugin test` instantiates the plugin and calls it: required members present,
types right, the prompt, model and effort passed through unchanged. `braid upgrade` runs
it on every plugin that is not braid's own.

A member the base class defines as raising `NotImplementedError` is optional: braid asks
whether a plugin overrides it, and does without it when it does not. Each one's docstring
says what braid does then.

## Agent

A coding agent CLI. Required:

- `available()` — whether this machine can run it: a probe, never a version check.
- `command(worktree, prompt, model, effort)` — the arguments that start it interactively
  in `worktree` on `prompt`, which must reach it unchanged. `model` and `effort` are
  `None` unless the person configured them, and are passed on as given. `worktree` is
  `None` for a seat that is not a worker, such as review, which runs in the worker's
  worktree but must not be taken for it: no worker hooks, no session read as its turn.

Optional:

- `headless_command(...)` — the same for a launcher with no terminal.
- `version()` — one line for `braid doctor`.
- `models()` — the catalog, a list of `Model`, so a configured model is checked; `None`
  when it cannot be read right now. A `Model` can name its `replaced_by` and the day it
  `retires`, which `braid doctor --fix` acts on.
- `efforts()` — the efforts the CLI accepts. Without it, a configured effort is an error.
- `prepare(worktree)` — ready a new worker's worktree before it starts, such as
  registering the CLI's hooks.
- `turn(worktree, since)` — the worker's latest turn read from the CLI's own sessions, a
  `Turn`, so `braid status` can tell working from stopped while the CLI is still open.
- `archive(worktree, since)` — move a reaped worker's sessions aside, never delete them.
- `checkout_probe(checkout)` — one line on what would stop a worker to ask a person
  something, for `braid doctor`.

Attributes: `skill_prefix`, what the CLI puts before a skill's name (`/` for Claude Code;
`None` hands the skill over as its markdown), and `injects_contract`, whether `prepare`
makes the CLI read the worker contract itself (otherwise braid puts it at the top of the
prompt).

## Launcher

Where a worker runs so a person can watch it. Required:

- `available()` — whether it can be used right now.
- `launch(worktree, title, command)` — start `command` in `worktree` under `title`;
  raise `BraidError` naming the call that failed.

Optional: `forget(worktree)` undoes what `launch` registered once the worker is reaped,
and `send(worktree, text)` types into the running worker's terminal.

Attributes: `headless`, true when a worker there has no terminal so the agent's headless
command is used, and `owns_worktree`, true when `forget` removes the worktree's
directory too.

## Source

Where a feature's slices live. Required:

- `slices(feature)` — the ids of the feature's slices.
- `read(feature, slice_id)` — a slice's markdown.
- `plan(feature)` — the feature's plan document, empty when there is none.
- `write_plan(feature, text)` — store the plan and return where it went.

Optional: `remove(feature)` deletes the slices once the feature is done, staged, and
returns the path to commit ([ADR 0003](adr/0003-a-feature-s-slices-are-deleted-when-it-lands.md));
without it the slices are the source's to close.

Each raises `BraidError` saying why when the source cannot be read.
