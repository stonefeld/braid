# Configuration

Every value braid uses is written in a file, and `braid config` prints each one with the
line it came from and the lines it overrode. braid has no defaults in its code and reads
no environment variable as configuration ([ADR 0005](adr/0005-configuration-has-two-owners-and-no-defaults.md)):
a missing value is an error naming the file to set it in. `braid init` writes a complete
starting point.

## Who owns what

| File | Owner | Committed |
|---|---|---|
| `.braid/config.ini` | the team: how this repository works | yes |
| `~/.config/braid/config.ini` | the person: how they work, in every repository | no |
| `.braid/local.ini` | the person, for this repository only; wins over the file above | no, git ignores it |
| `.braid/profiles/<name>.ini` | the team offers, the person chooses: `profile = <name>` in `local.ini` | yes |

Every key has one owner, and a key in the other owner's file is an error. The person's
value is looked up in `local.ini`, then the chosen profile, then
`~/.config/braid/config.ini`; the first that sets it wins. A profile cannot set
`max_workers` or `launcher`, which are facts about one machine.

The files are INI: `key = value`, `[section]` headers, `#` or `;` for a comment.

## The team's keys

```ini
schema = 1                # the configuration schema; docs/upgrading.md has one section per schema
source = files            # where slices live: a source plugin, files or github built in
keep_slices = no          # yes keeps a feature's slices once it is done (ADR 0003)
review = required         # required: braid land wants a review verdict of land first; or none
audit = required          # required: braid reap --feature wants an audit verdict of land first; or none

[source]
folder = docs/specs       # files only: slices are <folder>/<feature>/<id>.md
launchable_label = ready  # github only: only sub-issues with this label are slices
```

## The person's keys

```ini
schema = 1
agent = claude            # the agent of every seat that does not name its own
max_workers = 4           # how many workers braid wave runs at once on this machine
launcher = tmux           # where workers run: orca, herdr, tmux, detached, or a plugin

[design]                  # also [orchestrate], [work], [review] and [audit]
agent = claude
model = default           # default: the agent's CLI chooses
effort = high
skill = braid-design      # the skill the seat opens on

[standard]                # also [low] and [high]: a slice's complexity, for the work seat
model = default
effort = medium
skill = default
```

A seat's `model` and `effort` are checked against what its agent accepts: a model the
agent's catalog does not list, or an effort it has no control for, is an error naming
the line. `profile` is the one key only `.braid/local.ini` may set. `max_workers` holds
`braid wave` alone: a worker started by hand with `braid spawn` is one a person meant to add.

## The files braid writes

`.braid/run/` in every checkout braid runs in holds what braid and its sessions write:
logs, the review and audit verdicts, and in a worker's worktree its slice, contract,
report and status. It ignores itself, and is never committed.

Which feature a branch is for is `branch.<name>.braid-feature` in the repository's git
configuration, written by `braid plan`, `spawn`, `wave` and `orchestrate` and removed by
`braid reap --feature`. It is how `braid status` and `braid wait` need no argument
([ADR 0008](adr/0008-a-branch-knows-its-feature.md)).
