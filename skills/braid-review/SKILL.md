---
name: braid-review
description: Review one braid worker's diff against its slice, before it lands, and write the verdict `braid land` reads to .braid/run/review.md. Use in a worker's worktree when its work is finished.
---

# braid-review

You stand in one worker's worktree. You judge; you change nothing but the verdict file.

## Read

- The slice: `.braid/run/slice.md`.
- The diff: `git log --oneline` and `git diff` against the branch the worker was cut from, the base its commits sit on.
- The worker's report, `.braid/run/report.md`, as a claim to check, not evidence.
- `AGENTS.md` or `CLAUDE.md`: the house rules.

## Judge the diff, not the report

In the order they most often catch something:

1. The report claims a test the diff does not contain.
2. Files touched outside the slice.
3. A house rule broken.
4. A "done when" approximately met rather than met.
5. A bug: an input the new code gets wrong.

## Write the verdict

To `.braid/run/review.md`. The first line is exactly `verdict: land` or `verdict: fix`; then one finding per line, each specific enough to act on — the file, what is wrong, what to do:

```
verdict: fix
test/test_cache.py: the report claims an expiry test; there is none
cache.py:42: the lock is released before the write — hold it across both
```

`verdict: land` only when nothing must change. A worry that is not a defect is a finding under `verdict: land`, not a reason for `fix`.
