```braid
complexity: high
setup: no
blocked-by: 01-skeleton-and-test-harness
```

# Configuration: two owners, no defaults

Builds ADR 0005 on #01-skeleton-and-test-harness.

## What to build

- One registry of keys, each with its owner (`team` or `person`), its type and its allowed values. Team keys: `schema`, `source` and its options, `keep_slices`, `review`, `audit`. Person keys: `agent`, and `model`, `effort`, `skill` per seat (`design`, `orchestrate`, `work`, `review`, `audit`) and per complexity (`low`, `standard`, `high`); `max_workers`; `launcher`; `profile`.
- Read `.braid/config.ini` (team), `~/.config/braid/config.ini` (person), `.braid/local.ini` (person, this repository) and the profile `local.ini` names from `.braid/profiles/`. Order for person keys: `local.ini`, its profile, `~/.config`. A top-level `agent =` applies to every seat of that file unless the same file names one for a seat.
- `.braid/` is read from the repository's primary checkout, so a worktree sees the same configuration.
- Errors, each naming file and line: a key in a file its owner does not write; an unknown key; a value outside its type; a profile that sets a machine key (`max_workers`, `launcher`); a missing value at the moment it is needed; a `schema` other than braid's.
- `braid config`: every value in effect with its file and line, and the lines it overrode.
- No environment variable is read as configuration.

## Done when

Each error above has a test; `braid config` in a repository with all four files shows the right winner and source for every key.

Old bugs fixed here: a trailing comment became part of a value; an indented line was ignored but shown as set; a documented "lower `max_workers` wins" that was never applied.
