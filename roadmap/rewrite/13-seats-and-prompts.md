```braid
complexity: standard
setup: no
blocked-by: 02-configuration, 03-plugin-system
```

# Seats: `braid design`, `braid orchestrate`, and the review and audit seats

Builds ADR 0006 on #02-configuration and #03-plugin-system.

## What to build

- A seat resolves to agent, model, effort and skill from the person's configuration (#02-configuration), validated against the agent's model catalog when it has one.
- The seat's prompt names its skill the way that agent invokes skills, and adds the artifact the phase must leave: slices that pass `braid plan --check` (design); a feature landed through braid's commands (orchestrate); `.braid/run/review.md` (review) or `.braid/run/audit.md` (audit), each starting `verdict: land` or `verdict: fix` followed by findings.
- `braid design <feature>`, `braid orchestrate <feature>`; the review and audit seats are launched by the orchestrator through braid, in the worktree or on the feature branch.
- Every launch prints each seat's agent and the file and line it came from.

Ports `test/e2e.sh`: "the orchestrator's own seat", "the two questions, answered".

## Done when

Those scenarios pass, and a skill unknown to braid in the review seat yields a prompt that asks for the verdict file.
