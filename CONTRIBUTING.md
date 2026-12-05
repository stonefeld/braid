# Contributing

How a change gets into braid. The rules the code keeps are in [`AGENTS.md`](AGENTS.md)
and the tests; the decisions behind them are in [`docs/adr/`](docs/adr), one per file.

## Before you write anything

A change that contradicts an ADR starts as an issue arguing with that ADR's reasons, not
as code. Once the position has changed, the pull request carries a new ADR that
supersedes the old one, and the code follows. A bug, a plugin for an agent or launcher
braid has never heard of, a source of slices — just go.

## Running it

```bash
git clone https://github.com/stonefeld/braid && cd braid
./bin/braid doctor
make check
```

braid needs `git` 2.20 and `python3` 3.9. `make check` runs ruff, basedpyright in strict
mode and shellcheck through `uvx`, pinned, then `./test.sh`; it needs
[uv](https://docs.astral.sh/uv/) and nothing else. `make fix` formats and applies ruff's
fixes. `./test.sh cli rules` runs `test/test_cli.py` and `test/test_rules.py` alone.

The tests launch no agent and use no network. Each run gets its own `HOME`, `XDG_*` and
`TMPDIR`, so an installed braid and its configuration are never touched.

## Pull requests

Every change reaches `main` by a pull request, and CI has to pass before it merges: the
linters and the tests, on Linux and macOS, with Python 3.9. `main` is always releasable.

Name the branch after the change — `feat/…`, `fix/…`, `docs/…`, `chore/…` — never after
a version or a person. Rebase onto `main` to catch up; a merge of `main` into the branch
buries its conflicts where no reader looks.

The body says what was wrong, what changed and the alternatives rejected, how you know it
works, and `Closes #N`, one per line. A change in behaviour comes with a test that failed
without it: watch it fail, do not reason that it would have.

## Commits

[Conventional commits](https://www.conventionalcommits.org/), English, present tense:
`type(scope): what changed`, where the type is one of `feat` `fix` `docs` `refactor`
`test` `chore`. The body explains why — what was wrong, what it cost, why this fix and
not another — since the diff already says what. One change per commit.

The types are not decoration: they decide the next version and the release notes.

## Releases

Releases are cut by [release-please](https://github.com/googleapis/release-please),
configured in [`release-please-config.json`](release-please-config.json) and
[`.release-please-manifest.json`](.release-please-manifest.json) and run by
[`.github/workflows/release-please.yml`](.github/workflows/release-please.yml) on every
push to `main`.

It keeps one pull request open that bumps `VERSION` and writes `CHANGELOG.md` from the
commits since the last release: a `fix` is a patch, a `feat` a minor version, and a `!`
after the type or a `BREAKING CHANGE:` footer a major one. Merging that pull request tags
`vX.Y.Z` and publishes the GitHub release. Nobody edits `VERSION` by hand.

`install.sh` and `braid upgrade` resolve the latest release tag, never `main`, so nothing
reaches anybody until that pull request is merged. `--ref main` asks for the unreleased
tip on purpose.
