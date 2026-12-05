---
name: braid-plan
description: Turn slices or specs in any shape — another skill's tickets, a teammate's free-form notes, a PRD — into braid slices in the configured source, each with its braid block, passing `braid plan --check`. Use when the work is already decided but not yet written the way braid reads it.
---

# braid-plan

The work is decided; you make it launchable. You do not change what it is.

## 1. Read it all first

Every ticket or spec before writing any slice. Two pieces that quietly rewrite the same file are what this pass exists to catch, and neither mentions the other.

## 2. Write braid slices

One slice per piece a single worker can finish in one session without editing what another slice of the same wave edits. Keep the author's words: their acceptance criteria and scope go into the slice's prose. Write each to the configured source (`braid config` shows `source`; with `files` it is `<folder>/<feature>/<id>.md`, the folder under `[source]`), starting with its block:

```braid
complexity: standard
setup: no
blocked-by: 01-schema
```

- `complexity`: `low` (mechanical, fully specified), `standard`, `high` (cross-module, ambiguous, architectural). Never a model name.
- `setup`: `yes` only when the slice needs the repository's expensive setup hook; it serialises the slice.
- `blocked-by`: slices that must land first. Two slices that merely touch the same file are not blocked by each other — merge them, or give one the file.

## 3. Ask about what you cannot write

No checkable acceptance, a piece too large for one session, a complexity you cannot judge: stop and ask about that piece, naming the two readings and what each would produce. Never guess silently.

## 4. Check

```bash
braid plan --check <feature>
braid plan <feature>
```

The first must pass; show its waves and get them confirmed, then the second writes the plan. Do not start the orchestrator.
