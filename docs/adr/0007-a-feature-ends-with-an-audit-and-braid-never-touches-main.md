---
date: 2026-12-04
---

# A feature ends with an audit, and braid never touches main

A review reads one worker's diff before it lands and an audit reads the whole feature once every slice has; the team's configuration says whether each is required. A feature is done when its slices have landed, the gate is green, a required audit says `land` and its slices are removed; taking it to main is the team's business, not braid's.
