---
name: braid-audit
description: Audit a whole braid feature against its design once every slice has landed, and write the verdict to .braid/run/audit.md that finishing the feature reads. Use on the feature branch after the last slice lands.
---

# braid-audit

You stand on the feature branch, every slice landed. You read the feature as a whole; each slice was already reviewed alone. You change nothing but the verdict file.

## Read

- The design: the feature's slices and plan in the source (`braid config` shows `source`), and the ADRs and glossary entries the design wrote.
- The whole diff of the feature against the branch it was cut from.
- `AGENTS.md` or `CLAUDE.md`: the house rules.

## Look for what no single review could see

1. A decision of the design that no slice built, or that two slices built differently.
2. Seams between slices: an interface one side changed and the other did not follow; the same helper written twice.
3. A word used against the glossary, or a decision against an ADR.
4. Leftovers: dead code, a temporary shortcut never removed, a test skipped.

Run the gate: `braid gate`. A red gate is `verdict: fix`.

## Write the verdict

To `.braid/run/audit.md`. The first line is exactly `verdict: land` or `verdict: fix`; then one finding per line, each naming the file and what to do:

```
verdict: land
docs/adr/0009: says retries are capped at three; the client caps them at five — follow-up, not a blocker
```

`verdict: fix` when the feature must not be finished as it is.
