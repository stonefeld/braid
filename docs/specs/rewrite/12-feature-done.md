```braid
complexity: standard
setup: no
blocked-by: 11-gate-land-reap, 13-seats-and-prompts
```

# A feature is done: the audit, and the slices removed

Builds ADR 0007 and ADR 0003 on #11-gate-land-reap and #13-seats-and-prompts.

## What to build

`braid reap --feature <feature>` (or the command #13-seats-and-prompts settles on for it) finishes a feature only when every slice has landed, the gate is green on the feature branch, and — with `audit = required` — `.braid/run/audit.md` says `verdict: land`. Then: the `teardown-feature` hook, the landed refs of the feature removed, and, unless `keep_slices = yes`, a last commit removing the feature's slices. braid never touches main.

Ports `test/e2e.sh`: "a feature that is finished".

## Done when

That scenario passes, plus: a required audit missing blocks it; `keep_slices = yes` keeps them; issues are left for the source to close.
