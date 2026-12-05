---
date: 2026-12-04
---

# Landing needs a gate, even one that checks nothing

braid refuses to land work in a repository with no `gate` hook; one with nothing to check writes a gate that exits 0, which records that it was decided rather than forgotten.
