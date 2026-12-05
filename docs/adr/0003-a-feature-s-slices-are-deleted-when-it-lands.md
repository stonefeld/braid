---
date: 2026-12-04
---

# A feature's slices are deleted when the feature is done

A slice is a work order: once the feature is done, what it decided is in `docs/adr/` and what it built is described by the code and its tests, so its last commit removes the slices and git keeps them. A repository that wants them kept says so in its configuration.
