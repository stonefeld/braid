```braid
complexity: standard
setup: no
blocked-by: 10-wave-status-wait, 11-gate-land-reap, 12-feature-done, 14-init-learn-doctor, 15-install-and-upgrade
```

# Every scenario of the old engine, accounted for

Builds on #10-wave-status-wait, #11-gate-land-reap, #12-feature-done, #14-init-learn-doctor, #15-install-and-upgrade.

## What to build

Walk every section and assertion of `test/e2e.sh`, `test/agents.sh`, `test/slice.sh`, `test/schedule.sh` and `test/compat.sh`, and for each one name the new test that covers it, or the ADR that removed the behaviour. Write the missing tests. The list goes in the pull request, not in the repository.

## Done when

Nothing in the old suites is unaccounted for.
