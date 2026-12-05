---
date: 2026-12-04
---

# A phase is defined by what it leaves behind, not by the skill that does it

braid checks in code what each phase leaves — slices in a source, commits and a report, a verdict, a passing gate — and adds that artifact to the prompt of whatever skill a seat runs, so a skill that never heard of braid fills a phase unchanged. braid ships its own skill for each phase so it works with nothing else installed, and `braid-plan` turns slices of any other shape into braid's.

## Considered Options

- **Orchestration only, bring your own design and review**: every skill needed an adapter, and review was skipped because it fit nowhere.
