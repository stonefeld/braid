<div align="center">

# braid

**Parallel agents, one clean history.**

Run several coding agents at once, each in its own git worktree, then weave their
branches back into one feature branch that reads as though it had all been written
there in order.

</div>

---

A feature is cut into **slices**, each small enough for one agent to build alone. braid
derives the order they can be built in, launches each **wave** of them as **workers** in
their own worktrees, where you can watch them, and **lands** what they built on the
feature branch by rebase and fast-forward, running your repository's **gate** after each
one. No merge commits, no daemon, no database: the state is git and the files braid
writes beside each worker.

braid runs Claude Code, Codex and Cursor; workers run in orca, herdr, tmux or the
background; slices live in markdown files or GitHub issues. Each of those is a plugin,
and a repository or a machine can add its own.

## Install

```bash
curl -fsSL https://braid.stonefeld.net/install.sh | sh
```

That installs the latest release into `~/.local/share/braid` and links `braid` into
`~/.local/bin`. `--ref v1.0.0` pins a version; `braid upgrade` moves to another one later.
The short URL redirects to [`install.sh`](install.sh) in this repository.

braid needs `git` 2.20 and `python3` 3.9 — standard library only, nothing is installed
with pip — and at least one agent CLI. It runs on macOS, Linux and WSL2.

## A first feature

```bash
braid init                # this machine's configuration and the repository's .braid/
braid learn               # an agent writes the repository's hooks: setup, gate, teardown
braid doctor              # everything a wave needs, checked

braid design auth         # a session that leaves the feature's slices in docs/specs/auth/
braid plan auth           # the waves, derived from what each slice is blocked by
braid orchestrate auth    # a fresh session that runs the waves and lands the work
```

The orchestrator drives the rest with `braid wave`, `braid wait`, `braid status`,
`braid review`, `braid land` and `braid reap`. When every slice has landed,
`braid audit auth` reads the whole feature against its design and
`braid reap --feature auth` closes it. The pull request into your main branch is yours:
braid never touches the remote.

A slice is markdown with a `braid` block that says how much judgement it needs, whether
it needs the expensive setup, and what it is built on:

~~~markdown
# Add the OAuth callback endpoint

```braid
complexity: standard
setup: no
blocked-by: 01-schema
```
~~~

## Documentation

- `braid help` — every command, one line each
- [`docs/configuration.md`](docs/configuration.md) — every key, who owns it, where it is written
- [`docs/hooks.md`](docs/hooks.md) — what a repository provides, and the environment each hook receives
- [`docs/plugins.md`](docs/plugins.md) — writing an agent, a launcher or a source of slices
- [`docs/worker-contract.md`](docs/worker-contract.md) — what every worker is told
- [`docs/upgrading.md`](docs/upgrading.md) — what changes with each configuration schema
- [`docs/adr/`](docs/adr) — the decisions behind braid, and [`GLOSSARY.md`](GLOSSARY.md) its words
- [`CONTRIBUTING.md`](CONTRIBUTING.md) — getting a change into braid

## License

MIT
