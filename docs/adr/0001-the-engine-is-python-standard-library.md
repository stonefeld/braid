---
date: 2026-12-04
---

# The engine is Python 3.9, standard library only

The engine is one Python package started by a few lines of shell, because every parser braid had was already Python and bash 3.2 was behind most of what read badly. 3.9 is what macOS's command line tools install, and no third-party package is allowed, so installing braid never means installing an environment.

## Considered Options

- **Go**: one binary, at the cost of a toolchain and a build per platform for a one-maintainer project. Revisit only if `python3` itself becomes the obstacle.
