```braid
complexity: high
setup: no
```

# The package, the runner, and the rules as tests

## What to build

- `bin/braid` as a few lines of POSIX shell that find `python3` (3.9 or newer, or a clear error naming the version found) and run the `braid` package. The old `lib/` engine stays in the tree, unused, as the reference.
- `braid/cli.py` with a registry where each command is one module in `braid/commands/`; `version` and `help` as the first two. Unknown command: an error with the closest name.
- `braid/run.py`: the only way braid starts a process. `git(*args, cwd=...)` returns stripped stdout and raises `BraidError` carrying stderr; the same shape for any program.
- `braid/ui.py`: the only way braid prints. Results to stdout; progress to stderr and only when stderr is a TTY (a test runs a command through a pipe and finds no progress bytes).
- `BraidError` → one line on stderr, exit 1; nothing else prints a traceback.
- `./test.sh` runs `python3 -m unittest` over `test/`, with `HOME`, `XDG_*` and `TMPDIR` pointed at a fresh temporary directory for the whole run.

## Rules turned into tests

- Every Python file parses with `ast.parse(..., feature_version=(3, 9))`.
- No import outside the standard library (`sys.stdlib_module_names` is 3.10+, so a list checked into the test).
- No comment longer than two lines and no module docstring, across `braid/`, `plugins/`, `test/`, `bin/`.
- No test reaches the real home: the runner's temporary `HOME` is asserted at the start of the run, and a test fails if `pwd.getpwuid` or `~` expansion against the real home appears in `braid/` or `plugins/`.
- CI (`.github/workflows/`) runs `./test.sh` on macOS and Linux with Python 3.9.

## Done when

`./test.sh` is green, `bin/braid version` prints the version, and each rule above has a test that was seen failing.

Old bug fixed here: the old compat suite ran `install.sh` with the real `HOME`, relinking the person's `~/.agents/skills/braid-*` into a directory it then deleted.
