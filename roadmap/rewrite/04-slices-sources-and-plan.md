```braid
complexity: standard
setup: no
blocked-by: 02-configuration, 03-plugin-system
```

# Slices, their sources, and the plan

Builds on the configuration of #02-configuration and the `Source` base class of #03-plugin-system.

## What to build

- The braid block parser: the first ```` ```braid ```` fence, its keys (`complexity`, `setup`, `blocked-by`), an unknown or misspelt key is an error, CRLF bodies parse the same as LF.
- `plugins/source/files`: slices as markdown under the feature's folder; `plugins/source/github`: issues under a parent, with the team option `launchable_label`.
- The plan: waves derived from `blocked-by`, a cycle or an unknown id is an error (port `lib/schedule.py` and `test/schedule.sh`).
- `braid plan <feature>` writes the plan; `braid plan <feature> --check` validates without writing and is what a design phase must pass (ADR 0006); a source that cannot be read fails here, never mid-wave.

Ports `test/e2e.sh`: "slices", "slices in a tracker", "when the tracker does not answer", "an id that is not its own slug". Also `test/slice.sh`.

## Done when

Those scenarios pass against the new `braid`.

Old bug fixed here: a plan edited in GitHub's web UI (CRLF) got a second braid block, and the stale first one kept being read.
