```braid
complexity: standard
setup: no
blocked-by: 01-skeleton-and-test-harness, 03-plugin-system
```

# Installing and upgrading

Builds on #01-skeleton-and-test-harness and #03-plugin-system.

## What to build

- `install.sh` (`curl | sh`): the package and built-ins into braid's data directory, `bin/braid` onto `PATH`, the skills linked into `~/.agents/skills` and each agent's skills directory.
- `braid upgrade`: replaces braid's own files only — never `~/.config/braid/` or a repository's `.braid/` — then migrates configuration schemas (#14-init-learn-doctor) and runs `braid plugin test` on every fork and own plugin, listing the ones that broke.
- `braid version`.

Ports `test/e2e.sh`: "install", and what the old CI `install` job checked (install from a checkout, run through the symlink, an unknown command exits non-zero, a second install changes nothing) as tests in the suite. Also the installer cases of `test/compat.sh` (exit status, manifest, bootstrapper flags), against a temporary `HOME`.

## Done when

Install, upgrade with a fork present (kept, tested), and a second install all pass; nothing is written outside the temporary `HOME`.

Old bugs fixed here: when an agent's skills directory was itself a link to `~/.agents/skills`, linking replaced the shared link with one pointing at itself and broke every skill; upgrade's merge had no test.
