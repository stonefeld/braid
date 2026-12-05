# Plan — rewrite

```braid
wave 1: 01-skeleton-and-test-harness
wave 2: 02-configuration, 03-plugin-system
wave 3: 04-slices-sources-and-plan, 05-agent-claude, 06-agent-codex, 07-agent-cursor-agent
wave 4: 08-launchers, 13-seats-and-prompts, 15-install-and-upgrade
wave 5: 09-workers-and-hooks, 14-init-learn-doctor, 16-skills
wave 6: 10-wave-status-wait, 11-gate-land-reap
wave 7: 12-feature-done
wave 8: 17-parity-with-the-old-engine
wave 9: 18-cleanup-and-docs
```

## Contracts

<Only what spans slices: an interface two of them implement, an invariant they must
both hold, the shape of data passed between them. Anything that belongs to one slice
belongs in that slice.>

## Traps

<What will bite: coexistence with a legacy path, a chokepoint that has to keep
working, a module that looks unrelated and is not.>
