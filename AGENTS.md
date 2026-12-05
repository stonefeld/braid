# Working on braid

braid is being rewritten as a Python engine on `feat/rewrite`. What is decided is in `docs/adr/`, the words in `GLOSSARY.md`, the plan in `roadmap/rewrite/prd.md`. `lib/` and the shell suites in `test/` are the old engine: read them to learn what braid does today, never extend them.

- `make check` must pass: ruff, basedpyright (strict), shellcheck, then `./test.sh`. `make fix` formats and applies ruff's fixes.
- Python 3.9, standard library only; unions are `Optional[X]` and `Union[X, Y]`. Every process through `braid/run.py`, every printed line through `braid/ui.py`.
- Layout: `braid/commands/` one module per command, listed in `COMMANDS`; `braid/domain/` what braid knows — configuration, the repository, slices, workers; `braid/plugins/` the base classes and the loader; `plugins/` the built-ins.
- A module reads top-down: constants and types, then what it exports, then its private helpers (`_name`). No module-level state beyond constants.
- The obvious form over the clever one: a regex or an `if` over `frozenset(...).__contains__`, a loop over a comprehension that does not fit one line.
- A blank line between the steps of a function longer than a few lines.
- Test first, with `unittest`, and see the test fail without the change. Tests never touch the real `HOME`; `./test.sh` gives them their own.
- Comments: two lines at most, only what the code cannot say; cite the ADR instead of re-explaining it.
- English everywhere. Conventional commits; the body says why.
