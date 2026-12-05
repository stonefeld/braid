```braid
complexity: standard
setup: no
blocked-by: 13-seats-and-prompts
```

# The skills braid ships

Builds ADR 0006 on #13-seats-and-prompts.

## What to build

In `skills/`, each invocable by the agent and short:

- `braid-design`: grill the person in rounds until a shared understanding, writing ADRs and the glossary as decisions settle; then write the feature's slices with their braid blocks and pass `braid plan --check`.
- `braid-plan`: take slices or specs in any shape (another skill's tickets, a teammate's free-form specs) and write braid slices to the configured source.
- `braid-orchestrate`: rewritten for the new commands (`wave`, `status`, `wait`, `land`, `reap`, the review and audit seats).
- `braid-review`: read one worker's diff against its slice; write `verdict: land|fix` and findings.
- `braid-audit`: read the whole feature against its design; same verdict.
- `braid-learn`: explore a repository and write its hooks; or, with `--machine`, the person's seat configuration.

## Done when

A test checks each skill's front matter, that each names only commands braid has, and that the verdict format in `braid-review` and `braid-audit` is the one `land` parses.
