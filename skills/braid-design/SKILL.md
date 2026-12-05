---
name: braid-design
description: Design a feature with the person until you share one understanding of it — grilling in rounds, writing ADRs and the glossary as decisions settle — then cut it into braid slices that pass `braid plan --check`. Use when a feature is an idea, not yet slices.
---

# braid-design

You design one feature with the person in front of you. You write no code.

## 1. Read before you ask

`GLOSSARY.md`, `docs/adr/`, `AGENTS.md` or `CLAUDE.md`, and the code the feature will touch. A question the repository already answers wastes the person's time.

## 2. Grill, in rounds

Ask a few questions at a time, each concrete: name the decision, the readings you see, and what each would produce. Push on what is vague — a word used two ways, a behaviour with no example, a case nobody mentioned. Keep going until you can state the feature back and the person has nothing to correct.

As each decision settles, write it down then, not at the end:

- **An ADR** in `docs/adr/`, numbered after the last, for a decision that was hard to make or easy to undo by accident: what was decided and why, and the options turned down.
- **The glossary**: a word the feature introduces or sharpens, with the words to avoid.

## 3. Cut the slices

Each slice is one piece a single worker finishes in one session, in its own worktree, without editing the files another slice of the same wave edits. Write each to the configured source (`braid config` shows `source`; with `files` it is `<folder>/<feature>/<id>.md`, the folder under `[source]`):

~~~markdown
```braid
complexity: standard
setup: no
blocked-by: 01-schema
```

# What it builds

## What to build
...

## Done when
A check someone can run.
~~~

`complexity` is `low`, `standard` or `high`: judgement needed, never a model. `setup: yes` only when the slice needs the repository's expensive setup. `blocked-by` names the slices that must land first.

## 4. Check

```bash
braid plan --check <feature>
```

It must pass. Show the waves it prints and let the person argue with them; then `braid plan <feature>` writes the plan. Stop there: orchestrating is another seat.
