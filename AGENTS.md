# Working on braid

What is decided is in `docs/adr/`, the words in `GLOSSARY.md`. `make check` runs every rule a test can check; these are the ones it cannot.

- Run `make check` before you commit; `make fix` formats and applies ruff's fixes.
- Unions are `Optional[X]` and `Union[X, Y]`.
- Layout: `braid/commands/` one thin module per command; `braid/domain/` what braid knows — configuration, the repository, slices, workers; `braid/plugins/` the base classes, the loader and the templates; `plugins/builtin/` the plugins braid ships, each a folder with its `plugin.py`; `braid/cli.py` the command table. The engine's `__init__.py` files stay empty.
- Tests mirror that tree — `test/domain/`, `test/plugins/`, `test/builtin/<kind>/test_<name>.py` — and `test/scenarios/` runs `braid` end to end in a repository of its own; `./test.sh domain/config` runs one file.
- A module reads top-down: constants and types, then what it exports, then its private helpers (`_name`). No module-level state beyond constants.
- The obvious form over the clever one: a regex or an `if` over `frozenset(...).__contains__`, a loop over a comprehension that does not fit one line.
- A blank line between the steps of a function longer than a few lines.
- Test first, with `unittest`, and see the test fail without the change.
- Comments say only what the code cannot, and cite the ADR instead of re-explaining it.
- English everywhere. Conventional commits; the body says why.
