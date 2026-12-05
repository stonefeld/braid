```braid
complexity: high
setup: no
blocked-by: 02-configuration, 03-plugin-system, 05-agent-claude, 06-agent-codex, 08-launchers
```

# `braid init`, `braid learn`, `braid doctor`

Builds on #02-configuration, #03-plugin-system, #05-agent-claude, #06-agent-codex, #08-launchers.

## What to build

- `braid init`, deterministic and idempotent, no agent. On a machine without `~/.config/braid/config.ini`: detect agents and launchers, compute `max_workers` (half the cores, at most 4), write every person key explicitly (`model = default` where nothing is known). In a repository: `.braid/` with `config.ini` (every team key written), `hooks/`, `.gitignore` (`local.ini`, `run/`), and the choice of a profile if the repository offers any. One summary of what it will write and one confirmation; `--yes` without a TTY. Outside a git repository: an error.
- `braid learn` opens the `braid-learn` skill (#16-skills) in the design seat to write the repository's hooks; `braid learn --machine` to choose models and efforts per seat for the person's agents and plans.
- `braid doctor`: versions (git 2.20, python 3.9), agents and launchers available, configuration valid, each agent's checkout probe, models checked against catalogs, retiring models with their replacement. `--fix` applies only replacements an agent named, in the file the value came from, and shows the diff.
- Schemas: both configuration files carry `schema`; a migration in code per schema change, applied by `braid upgrade` (#15-install-and-upgrade) with its diff.

Ports `test/e2e.sh`: "what setup writes into braid.sh, and what reads it back" (as `init` writing `.braid/`), "install" (the doctor parts).

## Done when

`init` twice changes nothing; `doctor --fix` with a retiring codex model in a fixture cache rewrites the right file.
