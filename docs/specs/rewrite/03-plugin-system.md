```braid
complexity: high
setup: no
blocked-by: 01-skeleton-and-test-harness
```

# Plugins: base classes, the loader, and the commands that manage them

Builds on #01-skeleton-and-test-harness.

## What to build

- `braid/plugins/`: a base class per kind — `Agent`, `Launcher`, `Source` — whose abstract members are required and whose optional members default to "not supported". The docstring of each member is its documentation. Each plugin declares `api = 1`; the loader refuses another major, naming the folder.
- A plugin is a package, `<kind>/<name>/__init__.py`, with its private files beside it. Loaded from, first match wins: `<primary checkout>/.braid/plugins/`, `~/.config/braid/plugins/`, `plugins/` in braid.
- Contract tests per kind, runnable against any plugin.
- `braid plugin list` (kind, name, where it came from, what it shadows), `new <kind> <name>` (a working skeleton that passes its contract tests), `fork <kind> <name>` (copy a built-in into `~/.config/braid/plugins/`, recording braid's version), `diff <kind> <name>` (the fork against the current built-in), `drop <kind> <name>`, `test <kind> <name>`.

## Done when

A plugin in each of the three places is found in the right order; `fork` then `diff` after changing the built-in shows the change; `test` fails a plugin missing a required member with that member's name.

Old bug fixed here: `braid upgrade` deleted adapters people wrote, because they lived inside braid's own directory.
