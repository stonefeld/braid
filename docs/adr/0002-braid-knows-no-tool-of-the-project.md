---
date: 2026-12-04
---

# braid knows no tool of the project; the project's needs are hooks

braid knows git, agents and launchers, and nothing about databases, ports or package managers, so a repository with none of them runs a wave with no hooks at all. What a repository needs around a worker is an executable in `.braid/hooks/`, any language, run as a process whose only interface is a documented `BRAID_*` environment; a hook describes one repository, so it is copied between repositories, never installed as a plugin.

## Considered Options

- **Shell functions sourced into braid** (`braid.sh`): they reached braid's internals, so every engine change could break a project.
- **Commands in the configuration file**: a reinvented Makefile as soon as a step needs a directory or a condition.
