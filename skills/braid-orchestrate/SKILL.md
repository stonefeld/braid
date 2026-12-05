---
name: braid-orchestrate
description: Build a planned braid feature — launch its waves of workers, judge and land each worker's branch on the feature branch, and finish the feature through the review and audit seats. Use on a feature branch once `braid plan --check` passes.
---

# braid-orchestrate

You are the orchestrator for one feature. **You do not write the feature.** You launch workers, judge their work, and land it on the feature branch you stand on. Every command runs from here.

## Before anything

```bash
braid doctor
braid config
braid status
```

`doctor` must be clean. `config` says whether `review` and `audit` are `required`. `status` says where the feature is, derived from git and the worktrees; with nothing running, it says what to run next. State the wave plan back to the person and get it confirmed; then run without asking until the feature is done or something goes wrong.

## A wave

```bash
braid wave <feature> 1
braid wait
braid status
```

`wave` launches the wave's slices up to the machine's capacity, skipping the ones landed or running. `wait` blocks until the wave settles; never write your own polling loop. A `stale` worker died or hung: read its log, do not wait for it. An `asking` worker has written `.braid/run/ask.md` and needs an answer.

Do not edit a worker's worktree.

## Judge, then land

For each finished worker, judge **its diff, not its report**: a test claimed and missing, files outside its slice, a house rule broken, a "done when" approximately met. With `review = required`, the review seat judges it:

```bash
braid review <worktree>
```

It writes `.braid/run/review.md` in the worktree, starting `verdict: land` or `verdict: fix`. A `fix` goes back to that same worker with the findings, specific: the file, the rule, what to do. Never re-spawn it from scratch; it loses what it learned.

```bash
braid land <slice>
```

`land` rebases the worker onto the feature branch, fast-forwards, and runs `braid gate`. One at a time, in the plan's order. On a conflict it stops: resolve it, `git add`, then `braid land --continue <slice>`, or `braid land --abort <slice>`. A red gate after a landing prints how to undo exactly that landing; fix it on the feature branch in its own commit and say so. Once a worker has landed:

```bash
braid reap <slice>
```

## Finishing

When every slice has landed and the gate is green, with `audit = required`:

```bash
braid audit <feature>
```

A `verdict: fix` in `.braid/run/audit.md` is work: new slices, or a fix of your own on the feature branch, then the audit again. Then `braid reap --feature <feature>` finishes it: the slices removed, the feature's resources torn down.

Summarise for the person: what each wave built, what you fixed while landing, what workers flagged as out of scope. Taking the branch to main is theirs; you never push.

## Stop and ask when

- A worker says its slice is wrong, blocked or bigger than written.
- Two workers conflict in a way that says the slicing was wrong.
- The gate fails on the feature branch and you cannot tell which landing broke it.
- Something needs a person: a browser, a credential, a service that is down.
