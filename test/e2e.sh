#!/usr/bin/env bash
# A whole feature, end to end, in a repository created thirty seconds ago.
#
#   test/e2e.sh
#
# **No agent is ever launched.** A worker is simulated by committing in its worktree and
# running .braid/finish.sh, which is exactly what a real worker does — the one thing that
# cannot be tested is the agent, and pretending otherwise would only test a mock.
#
# The claim being defended is that braid works in a repository with no tests, no build,
# no .env and no tracker. Every default exists to make that true, and the only way to
# keep it true is to start from nothing each time.

set -uo pipefail

SOURCE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)" || exit 1
PASS=0
FAIL=0

ok() {
    printf '  \033[32mok\033[0m    %s\n' "$*"
    PASS=$((PASS + 1))
}
bad() {
    printf '  \033[31mFAIL\033[0m  %s\n' "$*"
    FAIL=$((FAIL + 1))
}
phase() { printf '\n\033[1m%s\033[0m\n' "$*"; }

is() {
    local label="$1" want="$2" got="$3"
    if [[ "$got" == "$want" ]]; then ok "$label"; else bad "$label — wanted '$want', got '$got'"; fi
}
has() {
    local label="$1" needle="$2" hay="$3"
    if [[ "$hay" == *"$needle"* ]]; then ok "$label"; else bad "$label — no '$needle' in: $hay"; fi
}
hasnt() {
    local label="$1" needle="$2" hay="$3"
    if [[ "$hay" == *"$needle"* ]]; then bad "$label — found '$needle'"; else ok "$label"; fi
}

# `cmd && ok … || bad …` is not if-then-else, and shellcheck is right to say so every
# time. These are, and they read better anyway.
check() {
    local label="$1"
    shift
    if "$@" >/dev/null 2>&1; then ok "$label"; else bad "$label"; fi
}
refute() {
    local label="$1"
    shift
    if "$@" >/dev/null 2>&1; then bad "$label"; else ok "$label"; fi
}

TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

export HOME="$TMP/home"
export XDG_DATA_HOME="$TMP/share" XDG_CONFIG_HOME="$TMP/config" XDG_STATE_HOME="$TMP/state"
export BRAID_WORKTREE_ROOT="$TMP/worktrees"
export BRAID_AGENTS=generic BRAID_GENERIC_CMD=true BRAID_LAUNCHER=detached
mkdir -p "$HOME"

echo
echo "braid end-to-end  ($TMP)"

# --- install ------------------------------------------------------------------

phase "install"
sh "$SOURCE/install.sh" --prefix "$TMP/bin" >/dev/null 2>&1
BRAID="$TMP/bin/braid"
check "installs onto PATH" test -x "$BRAID"
is "reports its version" "$(cat "$SOURCE/VERSION")" "$("$BRAID" version)"
# Which VERSION alone cannot answer: 0.1.0 says nothing about whether this engine came
# from the v0.1.0 tag or from main a week after it. Installed from a working copy here,
# so it is whatever git calls this checkout — the point is that something is recorded.
check "records what it was installed from" test -s "$XDG_DATA_HOME/braid/REF"
# What the bootstrapper tells the installer it handed over to. An environment variable
# rather than a flag, because that inner run may be a version that predates it — and this
# is the one behaviour a *newer* inner run has that the delegation to an older one never
# exercised. It is the path that runs the moment a release exists.
XDG_DATA_HOME="$TMP/reftest" BRAID_INSTALL_REF=v9.9.9 \
    sh "$SOURCE/install.sh" --no-symlink >/dev/null 2>&1
is "and honours the ref the bootstrapper hands it" "v9.9.9" "$(cat "$TMP/reftest/braid/REF")"
has "and doctor says so" "$(cat "$XDG_DATA_HOME/braid/REF")" "$("$BRAID" doctor 2>&1)"
has "flagging an engine that is not a release" "not a release" "$("$BRAID" doctor 2>&1)"

# --- a repository with nothing in it ------------------------------------------

phase "a repository created thirty seconds ago"
REPO="$TMP/project"
mkdir -p "$REPO"
cd "$REPO" || exit 1
git init -q -b main
git config user.email braid@example.com
git config user.name braid
printf 'one\ntwo\nthree\n' >app.txt
git add -A
git commit -qm "initial"

"$BRAID" init --no-learn >/dev/null 2>&1
check "init wrote braid.sh" test -f braid.sh
check "gitignored .braid/" grep -qx '.braid/' .gitignore
# `.braid/` is braid's own and is written without asking. Nothing else is: this
# repository names no agent with hooks, so it is handed no settings.json it did not ask
# for, and a .env pattern is proposed rather than committed on its behalf.
refute "and nothing else without being asked" test -d .claude
OUT=$("$BRAID" init --no-learn 2>&1)
has "proposing the one it did not write" ".env" "$OUT"

# The hooks belong to one agent, so they are installed where that agent was named and
# nowhere else. A repository that answered codex used to be handed them anyway, by the
# command that then told it the file was reviewed and committed.
HOOKED="$TMP/hooked"
mkdir -p "$HOOKED"
(
    cd "$HOOKED" || exit 1
    git init -q -b main && git commit -q --allow-empty -m "chore: init"
    BRAID_AGENTS="claude codex" "$BRAID" init --no-learn >/dev/null 2>&1
)
has "registered hooks by name, not by path" "braid hook guard-remote" \
    "$(cat "$HOOKED/.claude/settings.json" 2>/dev/null)"
(
    cd "$HOOKED" || exit 1
    rm -rf .claude
    BRAID_AGENTS="codex cursor-agent" "$BRAID" init --no-learn >/dev/null 2>&1
)
refute "and not where no agent uses them" test -d "$HOOKED/.claude"

# A re-run that adds nothing writes nothing. It used to rewrite the file to indent=2
# whatever it found and report that nothing had been added.
(
    cd "$HOOKED" || exit 1
    BRAID_AGENTS=claude "$BRAID" init --no-learn >/dev/null 2>&1
    python3 -c "import json,pathlib; p=pathlib.Path('.claude/settings.json'); d=json.loads(p.read_text()); p.write_text(json.dumps(d))"
    BEFORE=$(cat .claude/settings.json)
    BRAID_AGENTS=claude "$BRAID" init --no-learn >/dev/null 2>&1
    [[ "$BEFORE" == "$(cat .claude/settings.json)" ]]
)
check "a re-run that adds no hook rewrites no file" test "$?" -eq 0

# An agent installed after braid has no links, and a skill that arrives in an upgrade is
# linked nowhere for anybody. The installer was the only thing that ever linked them, so
# the remedy for either was rerunning `curl | sh`.
refute "no skills are linked for an agent nobody has" test -d "$HOME/.agents/skills"
mkdir -p "$HOME/.codex"
sh "$XDG_DATA_HOME/braid/lib/link-skills.sh" "$XDG_DATA_HOME/braid" >/dev/null 2>&1
check "an agent that appears later gets them" test -L "$HOME/.codex/skills/braid-plan"
check "through the directory agents share" test -L "$HOME/.agents/skills/braid-plan"

# Configuration and filesystem disagreeing means somebody changed an answer and nothing
# has acted on it. doctor is where that is said; braid init is what acts.
OUT=$(cd "$HOOKED" && BRAID_AGENTS=claude "$BRAID" doctor 2>&1)
hasnt "doctor is quiet when the scaffolding matches" "which is not here" "$OUT"
(cd "$HOOKED" && rm -rf .claude)
OUT=$(cd "$HOOKED" && BRAID_AGENTS=claude "$BRAID" doctor 2>&1)
has "and names what the configuration now calls for" ".claude/settings.json, which is not here" "$OUT"
has "and what makes it" "braid init" "$OUT"

# The one command somebody runs before they know anything about braid. It used to open
# whatever tier the adapter names for `design` — for Claude that is the most expensive
# model there is — with no flag to change it and nothing on screen saying you could.
OUT=$(BRAID_GENERIC_CMD='echo model={model} effort={effort}' \
    "$BRAID" learn --model haiku --effort medium </dev/null 2>&1)
has "setup takes a model, like the seats that always could" "model=haiku" "$OUT"
has "setup takes reasoning effort for its session" "effort=medium" "$OUT"
has "and names the escape hatch before opening anything" "braid learn --model" "$OUT"
has "and points at where the whole table is" "braid doctor" "$OUT"
# With nobody there to answer, it proceeds. Blocking on a prompt that cannot be seen is
# worse than the thing the prompt guards against — it would hang every CI run.
hasnt "and does not stop to ask when no one is there" "open it?" "$OUT"
hasnt "nor which agents this repository uses" "best first" "$OUT"

# Which agents a repository supports is a decision it makes and commits, and until it
# could be said at scaffold time every new braid.sh said `claude` whatever the person
# actually ran — after which setup opened a Claude session to tell them about it. The
# wrong agent, asking the wrong question, about an answer already written down.
listed() {
    # shellcheck disable=SC2016  # the braid.sh line is literal text, not an expansion
    printf ': "${BRAID_AGENTS:=%s}"' "$*"
}
"$BRAID" init --no-learn --agents "codex claude" >/dev/null 2>&1
has "setup takes the repository's agents, best first" "$(listed codex claude)" "$(cat braid.sh)"
OUT=$("$BRAID" init --no-learn --agents "gpt9000" 2>&1)
has "and refuses a name it has no adapter for" "no adapter for 'gpt9000'" "$OUT"
has "naming the ones it has" "codex" "$OUT"
has "and wrote nothing over the answer it already had" "$(listed codex claude)" "$(cat braid.sh)"
# --add-agent appends to what the file says. It used to append to a hardcoded "claude",
# so adding an agent to a repository that ran two others quietly dropped one of them.
"$BRAID" config set BRAID_AGENTS "codex claude generic" >/dev/null 2>&1
has "--add-agent appends to the list that is there" "$(listed codex claude generic)" "$(cat braid.sh)"
"$BRAID" init --no-learn --agents generic >/dev/null 2>&1

# --- the two halves of an agent CLI -------------------------------------------

# `codex exec` is documented as "run Codex non-interactively": it reads the prompt,
# works until it decides it is done, and has no way to ask anything. Every seat used to
# launch it, so `braid learn` under Codex did things to the repository and never reached
# the conversation it exists to have. The halves are not interchangeable, and the flags
# they accept are not the same either — exec rejects --ask-for-approval outright.
CODEX=$(BRAID_HOME="$XDG_DATA_HOME/braid" /bin/bash -c '
    # shellcheck disable=SC1091
    . "$BRAID_HOME/lib/agents/codex.sh"
    printf "seat:%s\nheadless:%s\neffort:%s\neffort-headless:%s\n" \
        "$(agent_command /w "" p)" "$(agent_command_headless /w "" p)" \
        "$(agent_command /w "" p high)" \
        "$(agent_command_headless /w "" p high)"')
hasnt "the codex seat somebody sits in front of is not codex exec" "seat:codex exec" "$CODEX"
has "it is the CLI that can ask a question" "seat:codex " "$CODEX"
has "told not to stop for approvals nobody is there to give" "--ask-for-approval never" "$CODEX"
has "while a detached worker still gets exec" "headless:codex exec" "$CODEX"
hasnt "which is never handed the flag it rejects" "--ask-for-approval" \
    "$(printf '%s\n' "$CODEX" | grep '^headless:')"
has "codex receives a per-session effort" "-c model_reasoning_effort=high" "$CODEX"
is "codex passes effort to interactive and headless commands" "2" \
    "$(printf '%s' "$CODEX" | grep -c 'model_reasoning_effort=high' | tr -d ' ')"
hasnt "codex omits an unset effort" "model_reasoning_effort" \
    "$(printf '%s\n' "$CODEX" | grep '^seat:')"

# Every agent in a wave runs with the same access, so that a slice is finishable or not
# on its own terms rather than on which agent drew it. Codex's workspace-write sandbox
# reads as the cautious choice and is not one: it leaves the worktree — the confinement
# that actually holds — exactly as git already had it, and takes away the network, which
# is `gh`, a database over TCP, and anything braid_provision could not install first.
has "codex is sandboxed no further than the worktree already sandboxes it" \
    "danger-full-access" "$CODEX"
hasnt "and not by a flag that would take the approval policy with it" \
    "dangerously-bypass-approvals-and-sandbox" "$CODEX"

CLAUDE=$(BRAID_HOME="$XDG_DATA_HOME/braid" /bin/bash -c '
    # shellcheck disable=SC1091
    . "$BRAID_HOME/lib/agents/claude.sh"
    printf "seat:%s\nheadless:%s\nplain:%s\n" \
        "$(agent_command /w opus p high)" \
        "$(agent_command_headless /w opus p high)" \
        "$(agent_command /w opus p)"')
has "claude receives the same portable effort" "--effort high" "$CLAUDE"
is "claude passes effort to interactive and headless commands" "2" \
    "$(printf '%s' "$CLAUDE" | grep -c -- '--effort high' | tr -d ' ')"
hasnt "claude omits an unset effort" "--effort" \
    "$(printf '%s\n' "$CLAUDE" | grep '^plain:')"

OUT=$(BRAID_GENERIC_CMD='echo model={model} effort={effort}' \
    "$BRAID" design --model zebra --effort medium 2>&1)
has "the generic adapter exposes effort too" "model=zebra effort=medium" "$OUT"
OUT=$(BRAID_GENERIC_CMD=true "$BRAID" design --effort max 2>&1)
has "provider-only effort is refused by the portable interface" \
    "expected: low, medium, high, xhigh" "$OUT"

# An adapter that predates the effort argument must not silently discard it. This is
# also the compatibility path for a newly merged adapter: accepting and recording an
# effort is dishonest until that adapter explicitly says how it carries the value.
OUT=$(BRAID_HOME="$XDG_DATA_HOME/braid" /bin/bash -c '
    # shellcheck disable=SC1091
    . "$BRAID_HOME/lib/agent.sh"
    BRAID_RUN_AGENT=legacy
    agent_check_effort high' 2>&1)
has "an adapter without effort support refuses a configured value" \
    "legacy does not support reasoning effort" "$OUT"

# --- what setup writes into braid.sh, and what reads it back -----------------

BS="$REPO/braid.sh"
cp "$BS" "$TMP/braid.sh.keep"

# One writer under all of it — the agents question, --agents, --add-agent, and the seat
# table. Rewritten in place where the line exists, so a repository never ends up holding
# two BRAID_AGENTS lines that disagree.
"$BRAID" init --no-learn --agents "codex" >/dev/null 2>&1
is "the list is rewritten in place, never duplicated" "1" \
    "$(grep -c 'BRAID_AGENTS:=' "$BS" | tr -d ' ')"

# The seat table is the largest lever there is on what a wave costs, and until setup
# asked, reaching it meant knowing that `braid doctor` prints a table and that the
# variables behind it exist. Nothing here is asked without a terminal, though: this
# command runs in CI, and a prompt nobody can see is worse than the default it guards.
OUT=$("$BRAID" init </dev/null 2>&1)
hasnt "the seat table is not asked about with nobody there" "change any of it?" "$OUT"

# What setup writes has to be what braid reads. These are the two layers that outrank
# BRAID_AGENTS, so a braid.sh that pins them is the whole point of asking per seat —
# an orchestrator on the agent with hooks, workers on the one you are paying for.
cat >"$BS" <<'SH'
: "${BRAID_AGENTS:=generic claude}"
: "${BRAID_AGENT_WORK:=generic}"
: "${BRAID_MODEL_STANDARD:=zebra}"
: "${BRAID_EFFORT_LOW:=low}"
: "${BRAID_EFFORT_STANDARD:=medium}"
: "${BRAID_EFFORT_HIGH:=xhigh}"
SH
OUT=$(env -u BRAID_AGENTS "$BRAID" doctor 2>&1)
# Runs of spaces collapsed: the agent column is as wide as the longest adapter braid
# ships, so asserting its padding would assert which adapters exist rather than which
# one resolved.
ROWS=$(printf '%s\n' "$OUT" | tr -s ' ')
has "a seat pinned in braid.sh is the seat that resolves" "standard generic via BRAID_AGENT_WORK" "$ROWS"
has "and the model it names is the model reported" "zebra" "$OUT"
has "doctor reports low-complexity effort" "low generic via BRAID_AGENT_WORK" "$ROWS"
has "doctor reports its resolved value" "effort: low" "$OUT"
has "doctor reports high-complexity effort" "high generic via BRAID_AGENT_WORK" "$ROWS"
has "doctor reports that resolved value too" "effort: xhigh" "$OUT"

# A malformed committed value stops spawn, so doctor must be red for the same reason.
# Merely proving that the provider still has an effort flag leaves the bad value hidden.
OUT=$(env -u BRAID_AGENTS BRAID_EFFORT_HIGH=banana "$BRAID" doctor 2>&1)
has "doctor rejects malformed effort" "unknown effort 'banana'" "$OUT"
has "malformed effort makes doctor fatal" "something above would stop a spawn" "$OUT"

cp "$TMP/braid.sh.keep" "$BS"
OUT=$(env -u BRAID_AGENTS "$BRAID" doctor 2>&1)
has "an old config leaves effort to the CLI" "effort: (the CLI chooses)" "$OUT"

cp "$TMP/braid.sh.keep" "$BS"

# Existing repositories are never migrated implicitly. The table reopens on its own
# command, with no scaffolding and no agent session behind it.
OUT=$(cd "$REPO" && python3 "$SOURCE/test/ask.py" \
    'y||high||xhigh|||low||medium||high' -- "$BRAID" config 2>&1)
has "an existing repository can reopen the cost table" "change any of it?" "$OUT"
hasnt "which opens no setup agent" "about to open a session" "$OUT"
has "and records design effort" 'BRAID_EFFORT_DESIGN:=high' "$(cat "$BS")"
has "and records orchestrator effort" 'BRAID_EFFORT_ORCHESTRATE:=xhigh' "$(cat "$BS")"
has "and records standard-slice effort" 'BRAID_EFFORT_STANDARD:=medium' "$(cat "$BS")"
# It was a flag on a command that did three jobs. That command is gone outright — not an
# alias, and not a line in the table saying where it went, because the table is what
# somebody reads to learn the surface.
OUT=$("$BRAID" setup 2>&1)
has "the command it was a flag on is unknown" "unknown command 'setup'" "$OUT"
has "and the error shows what the commands are" "Preparing a repository" "$OUT"
hasnt "without naming the one that went" "setup " "$(printf '%s' "$OUT" | sed 1d)"

cp "$TMP/braid.sh.keep" "$BS"

# The project launch hook keeps its original three arguments and gets effort as an
# optional fourth, so an existing three-argument function remains source-compatible.
cat >>"$BS" <<'SH'
braid_agent_command() {
    printf 'printf %%s %q' "argc=$# model=$2 prompt=$3 effort=${4:-}"
}
SH
OUT=$("$BRAID" design --model zebra --effort high "review this" 2>/dev/null)
has "a custom launch command receives effort as its fourth argument" \
    "argc=4 model=zebra prompt=review this effort=high" "$OUT"

# agent.sh names `braid <cmd> --agent <supported>` in every resolution failure, so the
# commands it names have to accept it. A seat whose model can be overridden for one run
# and whose agent cannot is the odd half of a pair.
OUT=$("$BRAID" design --agent nosuchagent "review this" 2>&1)
hasnt "design parses --agent" "unknown argument: --agent" "$OUT"

cp "$TMP/braid.sh.keep" "$BS"

# --- the two questions, answered ----------------------------------------------

# Both are guarded by `-t 0`, so redirecting stdin exercises the branch that skips them.
# Under a pty they are answered instead. Still no agent: these are braid's own questions,
# asked in its own voice, and until now the only way to reach them was by hand.
phase "the questions setup asks before it opens anything"
ASKED="$TMP/asked"
mkdir -p "$ASKED"
(
    cd "$ASKED" || exit 1
    git init -q -b main
    git config user.email braid@example.com
    git config user.name braid
    printf 'x\n' >app.txt
    git add -A
    git commit -qm initial
) >/dev/null 2>&1

# Agents, then yes to the table, then a model for design and nothing for the remaining
# ten model/effort prompts, then no to opening a session. Built instead of counted as a
# run of pipes: adding a row to the table should make this intention obvious to edit.
SETUP_ANSWERS='generic|files|y|zebra'
for _ in 1 2 3 4 5 6 7 8 9 10; do SETUP_ANSWERS="$SETUP_ANSWERS|"; done
SETUP_ANSWERS="$SETUP_ANSWERS|n"
OUT=$(cd "$ASKED" && python3 "$SOURCE/test/ask.py" "$SETUP_ANSWERS" -- "$BRAID" init 2>&1)
has "it asks which agents this repository uses" "best first" "$OUT"
has "showing what is installed rather than deciding it" "installed here:" "$OUT"
has "then what each seat and each level costs" "change any of it?" "$OUT"
has "naming every seat" "orchestrate" "$OUT"
has "and every complexity level" "complexity: high" "$OUT"
# shellcheck disable=SC2016  # the braid.sh assignment is literal text, not an expansion
is "the answer reaches braid.sh" 'zebra' \
    "$(sed -n 's/^: "${BRAID_MODEL_DESIGN:=\(.*\)}"$/\1/p' "$ASKED/braid.sh")"
# Rewritten where the template already listed it, never appended: a file whose settings
# accumulate at the bottom has them in three places after two runs, and the point of the
# block is that what you came to change is in one.
# shellcheck disable=SC2016  # a braid.sh assignment, literal text rather than an expansion
is "written once, in place" "1" \
    "$(grep -c '^: "${BRAID_MODEL_DESIGN' "$ASKED/braid.sh")"
# shellcheck disable=SC2016  # the same literal, read for where it sits rather than how often
VALUE_AT=$(grep -n '^: "${BRAID_MODEL_DESIGN' "$ASKED/braid.sh" | cut -d: -f1)
FIRST_FN=$(grep -n '^braid_provision()' "$ASKED/braid.sh" | cut -d: -f1)
check "and above every function, where the values live" test "$VALUE_AT" -lt "$FIRST_FN"
# braid_config read braid.sh before any of this was written, so an answer that only
# reached the file would be an answer the session it opens never sees.
has "and reaches the session about to be opened" "model: zebra" "$OUT"
has "while an empty answer keeps the adapter's" "the CLI chooses" "$OUT"
# shellcheck disable=SC2016  # the braid.sh assignment is literal text, not an expansion
check "and what was not answered keeps its line, inert" \
    grep -q '^# : "${BRAID_MODEL_ORCHESTRATE:=}"' "$ASKED/braid.sh"

# A repository-level effort is inherited by workers without changing their slices.
# shellcheck disable=SC2016  # the braid.sh assignment is literal text, not an expansion
printf '\n: "${BRAID_EFFORT_LOW:=medium}"\n' >>"$BS"

git add -A
git commit -qm "chore: braid"

git checkout -q -b feat/auth

# --- slices -------------------------------------------------------------------

phase "the configuration layers, in the order they are documented in"

# ~/.config/braid/config is sourced, so a bare assignment in it reaches a variable
# somebody exported for one command. The reference states the opposite order — one
# command beats this machine — and that order is the whole reason the layers exist.
mkdir -p "$XDG_CONFIG_HOME/braid"
printf 'BRAID_MAX_WORKERS=9\n' >"$XDG_CONFIG_HOME/braid/config"
OUT=$(cd "$REPO" && "$BRAID" doctor 2>&1)
has "the machine file is read at all" "9 workers at once" "$OUT"
OUT=$(cd "$REPO" && BRAID_MAX_WORKERS=2 "$BRAID" doctor 2>&1)
has "and one command still beats this machine" "2 workers at once" "$OUT"
# What a machine may say is what is true of the machine. Everything else in that file is
# a decision somebody reviewed, and a file nobody else can see must not overrule one.
cat >"$XDG_CONFIG_HOME/braid/config" <<'CFG'
# a comment, and a blank line follow

BRAID_MAX_WORKERS=3
BRAID_AGENTS=codex
BRAID_PUSH_GUARD=0
BRAID_NONSENSE=x
not even an assignment
CFG
OUT=$(cd "$REPO" && "$BRAID" config list 2>&1)
has "a machine fact is taken" "BRAID_MAX_WORKERS" "$OUT"
has "and attributed to the machine" "machine" "$OUT"
has "a repository's decision is refused" \
    "BRAID_AGENTS is this repository's to decide" "$OUT"
has "the push guard is refused for its own reason" \
    "BRAID_PUSH_GUARD decides what a worker may push to" "$OUT"
has "a name braid does not have is told apart from both" \
    "BRAID_NONSENSE is not a braid setting" "$OUT"
has "and a line that is not an assignment is not run" \
    "is not KEY=value" "$OUT"
# The refusal has to be real, not only reported: the value braid uses is still the
# repository's, and BRAID_AGENTS resolving to codex here would break every later phase.
OUT=$(cd "$REPO" && "$BRAID" config get BRAID_AGENTS 2>/dev/null)
refute "and the refused value never reaches resolution" test "$OUT" = "codex"
OUT=$(cd "$REPO" && "$BRAID" config set BRAID_AGENTS codex --machine 2>&1)
has "writing one there is refused too, with where it belongs" \
    "braid config set BRAID_AGENTS" "$OUT"
rm -f "$XDG_CONFIG_HOME/braid/config"

# Transitional, and deleted with the table it covers: braid doctor carries a list of
# names this release retired, and both go when nobody has a braid.sh old enough to hold
# one. Until then a renamed variable is not aliased, so the only thing standing between a
# committed setting and silence is being told. It is reported from braid.sh, where people write
# these, and from the environment separately — braid.sh has been sourced by the time
# doctor looks, so only an export counts as the latter.
cp "$BS" "$TMP/braid.sh.layers"
# shellcheck disable=SC2016  # a braid.sh line, literal text rather than an expansion
printf ': "${BRAID_PERMISSION_MODE:=plan}"\n' >>"$BS"
OUT=$(cd "$REPO" && "$BRAID" doctor 2>&1)
has "a renamed variable is not silently ignored" \
    "BRAID_PERMISSION_MODE is set in braid.sh" "$OUT"
has "and doctor says what it is called now" "BRAID_CLAUDE_PERMISSION_MODE" "$OUT"
cp "$TMP/braid.sh.layers" "$BS"
OUT=$(cd "$REPO" && BRAID_AGENT_CMD=anything "$BRAID" doctor 2>&1)
has "an exported one is told apart from a committed one" \
    "BRAID_AGENT_CMD is set in the environment" "$OUT"

phase "the shape of an argument"

# A flag that takes a value used to take whatever came next, flag or not: this ran on a
# model called --effort and took the next word for the slice.
OUT=$(cd "$REPO" && "$BRAID" spawn --model --effort 01-login 2>&1)
has "a flag is not a value" "is another flag" "$OUT"
OUT=$(cd "$REPO" && "$BRAID" spawn --model 2>&1)
has "and a missing one is braid's error, not bash's" "error: --model needs a value" "$OUT"

# Two commands parsed nothing at all, so `braid doctor --help` ran doctor.
OUT=$(cd "$REPO" && "$BRAID" doctor --help 2>&1)
has "a command that takes no flag still answers --help" "braid doctor" "$OUT"
hasnt "rather than running" "checking" "$OUT"
OUT=$(cd "$REPO" && "$BRAID" next --bogus 2>&1)
has "and says so about anything else" "this command takes none" "$OUT"

# `--` ends option parsing, so a positional that starts with a dash is still a
# positional. Nothing handled it, in any command.
OUT=$(cd "$REPO" && "$BRAID" plan -- --not-a-feature 2>&1)
hasnt "-- ends the flags" "unknown argument" "$OUT"

# "say what would happen and change nothing" had two spellings across four commands.
OUT=$(cd "$REPO" && "$BRAID" upgrade --dry-run 2>&1)
hasnt "and one spelling means it everywhere" "unknown argument" "$OUT"

phase "changing a value without an agent and without an editor"
cp "$BS" "$TMP/braid.sh.before-config"

OUT=$(cd "$REPO" && "$BRAID" config set BRAID_MAX_WORKERS 6 2>&1)
has "set says where it wrote" "braid.sh" "$OUT"
has "and what the value was" "was:" "$OUT"
has "and what it is now" "now:  6" "$OUT"
is "get reads it back" "6" "$(cd "$REPO" && "$BRAID" config get BRAID_MAX_WORKERS 2>/dev/null)"
# The template ships every value commented out, so setting one activates the line where
# it already is. Twice would mean the file grows a second copy at the bottom.
cd "$REPO" && "$BRAID" config set BRAID_MAX_WORKERS 7 >/dev/null 2>&1
# shellcheck disable=SC2016  # a braid.sh assignment, literal text rather than an expansion
is "and writes one line however often it is set" "1" \
    "$(grep -c '^: "${BRAID_MAX_WORKERS' "$BS")"

OUT=$(cd "$REPO" && "$BRAID" config 2>&1)
has "the table says which layer an answer came from" "braid.sh" "$OUT"
OUT=$(cd "$REPO" && BRAID_MAX_WORKERS=2 "$BRAID" config 2>&1)
has "an exported value is named as one" "environment" "$OUT"
has "and called out as invisible to everybody else" "not what your coworkers get" "$OUT"

OUT=$(cd "$REPO" && "$BRAID" config set BRAID_NONSENSE x 2>&1)
has "a name braid does not have is refused" "is not a braid setting" "$OUT"
has "and the refusal says where the names are" "docs/reference/configuration.md" "$OUT"

# Not BRAID_LAUNCHER: this suite exports one, and an exported value outranks both files
# — which is the behaviour, and would make this assert the wrong layer.
OUT=$(cd "$REPO" && "$BRAID" config set BRAID_STALE_SECONDS 900 --machine 2>&1)
has "--machine writes the other file" "config" "$OUT"
check "and the machine file has it" grep -qx 'BRAID_STALE_SECONDS=900' "$XDG_CONFIG_HOME/braid/config"
OUT=$(cd "$REPO" && "$BRAID" config 2>&1)
has "which the table then attributes to the machine" "machine" "$OUT"
rm -f "$XDG_CONFIG_HOME/braid/config"
cp "$TMP/braid.sh.before-config" "$BS"

phase "slices and a schedule"
D="braid/features/auth"
mkdir -p "$D"
slice() {
    # shellcheck disable=SC2016  # the braid fence is literal text, not an expansion
    printf '# %s\n\n```braid\ncomplexity: %s\nsetup: %s\nblocked-by: %s\n```\n\n## What to build\n\n%s\n' \
        "$1" "$2" "$3" "$4" "$5" >"$D/$1.md"
}
slice 01-login standard no "" "Add a login route. This slice needs setup: yes is a sentence, not a field."
slice 02-session standard no "" "Add the session store."
slice 03-audit low no "" "Add an audit line."
slice 04-e2e standard yes "01-login" "Drive it through a browser."

has "prose above the block does not become a field" "wave 1" "$("$BRAID" plan --dry-run 2>&1)"
"$BRAID" plan >/dev/null 2>&1
PLAN=$(cat "$D/plan.md")
has "wave 1 holds the independent slices" "wave 1: 01-login, 02-session, 03-audit" "$PLAN"
has "a blocked slice waits" "wave 2: 04-e2e" "$PLAN"
has "the plan keeps room for what only it holds" "## Contracts" "$PLAN"

# --- a wave -------------------------------------------------------------------

phase "a wave"
# What braid supplies to a project's own provisioning, used the way a project would use
# it: a name derived from the slice, written where the worker can see it. And the same
# name recomputed in braid_teardown, once the worktree it describes is gone — which is
# the promise the helper makes and the reason it does not live in a file only spawn read.
export SUFFIXES="$TMP/suffixes"
cat >>"$BS" <<'TXT'
braid_provision() { printf '%s' "$(worker_suffix "$2")" >"$1/.braid/suffix"; }
braid_teardown() { printf '%s=%s\n' "$2" "$(worker_suffix "$2")" >>"$SUFFIXES"; }
TXT
git add -A
git commit -qm "chore: name what each worker gets its own of"
"$BRAID" wave 1 >/dev/null 2>&1
COUNT=$(git worktree list | grep -c 'agent-')
is "one worktree per slice" "3" "$COUNT"

W() { printf '%s/agent-%s' "$BRAID_WORKTREE_ROOT" "$1"; }
# Three branches standing exactly where they were cut are ancestors of the feature
# branch, which is also the shape of three branches that were integrated and rebased.
# next read them as landed and told you to reap a wave that had just been launched.
# These three exit at once — the simulated agent is `true` — so once they have, they are
# finished and not integrated, which is `ready`; a real one would be `running`. Neither
# is landed. Waited for, because on a slow runner the third was still writing its status.
"$BRAID" wait --timeout 60 >/dev/null 2>&1
NEXT=$("$BRAID" next 2>&1)
has "fresh workers are not landed" "3 ready" "$NEXT"
hasnt "none of them" "landed" "$NEXT"
has "and next says to judge them, not to reap them" "braid integrate" "$NEXT"

# The same command again — after a queue timeout, or by an orchestrator that lost track —
# relaunched slices that were running or already integrated, from scratch.
OUT=$("$BRAID" wave 1 2>&1)
is "a wave run again launches nothing twice" "3" "$(git worktree list | grep -c 'agent-')"
has "and says why" "already launched" "$OUT"
# A wave from the plan is built on the waves before it; launched early, a worker starts
# from a branch without the code its slice depends on.
OUT=$("$BRAID" wave 2 2>&1)
is "a wave whose blockers are not in is refused" "1" "$?"
has "naming what it waits for" "04-e2e needs 01-login" "$OUT"
refute "and nothing launches" test -d "$(W 04-e2e)"
# A bare number the plan has no wave for is a slice: `02` in files mode, an issue number
# with a tracker. Both were refused as missing waves.
slice 07 low no "" "Named by number."
has "a number that is not a wave is a slice" "would launch 1" "$("$BRAID" wave 07 --dry-run 2>&1)"
rm "$D/07.md"
has "and one that is neither says both" "no wave 9 in this feature's plan" "$("$BRAID" wave 9 2>&1)"
# One slice that could not launch is a wave that is not the one asked for.
slice 11-broken low maybe "" "Its block does not parse."
"$BRAID" wave 11-broken >/dev/null 2>&1
is "a wave that launched less than it was given fails" "1" "$?"
rm "$D/11-broken.md"
check "provisioning reaches a worker" test -s "$(W 01-login)/.braid/suffix"
S1=$(cat "$(W 01-login)/.braid/suffix")
S2=$(cat "$(W 02-session)/.braid/suffix")
check "and no two workers are given the same name" test "$S1" != "$S2"
is "the name is the slice's own number" "01" "$S1"

# The single most expensive thing braid can get wrong here: if a worker can commit
# .braid/, every worker commits a different version of the same paths and every
# integration after the first conflicts on files no slice mentions.
(cd "$(W 01-login)" && git add -A)
STAGED=$(git -C "$(W 01-login)" status --porcelain | grep '\.braid' || true)
is "a worker cannot commit .braid/" "" "$STAGED"

# --- when the tracker does not answer -----------------------------------------

phase "a tracker that cannot be reached"
# `could not read the sub-issues of #1` is true and useless: it is the same sentence for
# gh missing, gh logged out, no network, and an issue that does not exist, and those have
# four different remedies. A fake gh makes both branches deterministic — the real one is
# installed and authenticated on this machine and neither on CI.
mkdir -p "$TMP/fakebin"
printf '#!/bin/sh\nexit 1\n' >"$TMP/fakebin/gh"
chmod +x "$TMP/fakebin/gh"
OUT=$(PATH="$TMP/fakebin:$PATH" BRAID_SLICE_SOURCE=github "$BRAID" plan --prd 1 2>&1)
has "a logged-out gh says how to log in" "gh auth login" "$OUT"

# shellcheck disable=SC2016  # $1 belongs to the fake gh, not to this script
printf '#!/bin/sh\ncase "$1" in auth) exit 0 ;; *) exit 1 ;; esac\n' >"$TMP/fakebin/gh"
OUT=$(PATH="$TMP/fakebin:$PATH" BRAID_SLICE_SOURCE=github "$BRAID" plan --prd 1 2>&1)
has "a working gh points at the issue instead" "about the issue itself" "$OUT"
hasnt "and does not send you to log in again" "gh auth login" "$OUT"
# The failure to list is not the same event as there being nothing to list, and saying
# both is saying one of them wrongly.
hasnt "nor contradicts itself with 'no slices found'" "no slices found" "$OUT"

DOC=$(PATH="$TMP/fakebin:$PATH" BRAID_SLICE_SOURCE=github "$BRAID" doctor 2>&1)
has "doctor treats the tracker as a precondition" "slices: github" "$DOC"
has "and files mode says so too" "slices: files" "$("$BRAID" doctor 2>&1)"
rm -rf "$TMP/fakebin"

# --- what a worker's own run leaves behind ------------------------------------

phase "junk a fresh worktree makes and the project never ignores"
# The contract tells every worker to commit everything. A worktree is a fresh checkout
# where a full install and test run happen, and that produces things a repository may
# genuinely not ignore, because in the human's checkout they never appear. One `git add
# -A` and every integration afterwards carries them.
cat >>braid.sh <<'TXT'
BRAID_WORKER_IGNORE='.pytest_cache/
*.coverage'
TXT
printf '.DS_Store
' >"$HOME/.gitignore-global"
git config --global core.excludesFile "$HOME/.gitignore-global"
slice 96-junk low no "" "Do nothing."
"$BRAID" spawn "$D/96-junk.md" --no-launch >/dev/null 2>&1
is "a worker records its resolved effort" "medium" "$(cat "$(W 96-junk)/.braid/effort")"
mkdir -p "$(W 96-junk)/.pytest_cache"
touch "$(W 96-junk)/.pytest_cache/x" "$(W 96-junk)/run.coverage" \
    "$(W 96-junk)/.DS_Store" "$(W 96-junk)/real.txt"
DIRTY=$(git -C "$(W 96-junk)" status --porcelain)
has "the real file still shows" "real.txt" "$DIRTY"
hasnt "the project's declared junk does not" "pytest_cache" "$DIRTY"
hasnt "nor the glob" "run.coverage" "$DIRTY"
# Setting core.excludesFile per worktree replaces the person's global one, so braid seeds
# it with theirs — otherwise it would silently un-ignore their .DS_Store in every worker.
hasnt "and their own global ignores survive it" ".DS_Store" "$DIRTY"
# Nothing about the repository or the human's checkout changed to make that true.
touch "$REPO/run.coverage"
has "the human's checkout is untouched" "run.coverage" "$(git status --porcelain)"
rm -f "$REPO/run.coverage"
hasnt "and the project's .gitignore was not edited" "coverage" "$(cat .gitignore)"
"$BRAID" reap 96-junk --force >/dev/null 2>&1
git config --global --unset core.excludesFile

# --- the contract reaches an agent that has no hooks --------------------------

phase "the contract, for an agent with no hooks"
# This shipped broken. spawn defined agent_injects_contract in the adapters and never
# called it, so an agent without a session hook — Codex, generic, anything future —
# received a prompt with the slice in it and no contract at all. Nothing here caught it
# because the simulated agent does not read its prompt; a real wave did, immediately,
# by finishing without committing.
slice 99-contract low no "" "Do nothing."
BRAID_GENERIC_CMD='echo {prompt}' "$BRAID" spawn "$D/99-contract.md" >/dev/null 2>&1
sleep 1
PROMPTED=$(cat "$(W 99-contract)/.braid/session.log" 2>/dev/null)
has "the whole contract is in the prompt" "# Worker contract" "$PROMPTED"
has "including the rule that costs the most" "You commit everything" "$PROMPTED"
has "and the slice after it" "Do nothing." "$PROMPTED"
check "and it is on disk too" test -s "$(W 99-contract)/.braid/contract.md"
"$BRAID" reap 99-contract --force >/dev/null 2>&1

# --- house rules, appended rather than copied ---------------------------------

phase "a project's own rules, appended to the contract"
# The alternative braid shipped with was replace-or-nothing: six house rules cost a copy
# of the whole contract, and every later fix to the bundled one missed the copy silently.
mkdir -p docs
printf '# House rules\n\nNever migrate the shared schema.\n' >docs/worker-rules.md
slice 98-rules low no "" "Do nothing."
BRAID_GENERIC_CMD='echo {prompt}' "$BRAID" spawn "$D/98-rules.md" >/dev/null 2>&1
sleep 1
PROMPTED=$(cat "$(W 98-rules)/.braid/session.log" 2>/dev/null)
COMPOSED=$(cat "$(W 98-rules)/.braid/contract.md" 2>/dev/null)
has "the bundled contract still arrives" "# Worker contract" "$COMPOSED"
has "under a heading braid supplies" "## House rules" "$COMPOSED"
has "with the project's own text after it" "Never migrate the shared schema." "$COMPOSED"
is "and the bundled contract appears once" "1" \
    "$(printf '%s\n' "$COMPOSED" | grep -c '^# Worker contract$')"
has "the prompt carries exactly what is on disk" "$COMPOSED" "$PROMPTED"
CTX=$(printf '{"cwd":"%s"}' "$(W 98-rules)" | "$BRAID" hook session-start)
has "and so does the session hook" "Never migrate the shared schema." "$CTX"
"$BRAID" reap 98-rules --force >/dev/null 2>&1

# Claude Code inlines a hook's context only up to about ten thousand characters and shows
# the first two thousand of anything longer, so a project with long house rules had every
# worker reading the contract's opening paragraphs and nothing else.
python3 -c 'print("# House rules\n\n" + "Every rule here matters, and this one is long. " * 200)' >docs/worker-rules.md
slice 96-long-rules low no "" "Do nothing."
"$BRAID" spawn "$D/96-long-rules.md" --no-launch >/dev/null 2>&1
CTX=$(printf '{"cwd":"%s"}' "$(W 96-long-rules)" | "$BRAID" hook session-start |
    python3 -c 'import json, sys; print(json.load(sys.stdin)["hookSpecificOutput"]["additionalContext"])')
is "a context over the limit is brought under it" "yes" \
    "$(python3 -c 'import sys; print("yes" if len(sys.argv[1]) <= 9000 else len(sys.argv[1]))' "$CTX")"
has "the bundled contract still arrives whole" "never touch the remote" "$CTX"
has "and the house rules are pointed at" "read them now, in .braid/contract.md" "$CTX"
has "and so is the slice" "It is in .braid/slice.md" "$CTX"
printf '# House rules\n\nNever migrate the shared schema.\n' >docs/worker-rules.md
"$BRAID" reap 96-long-rules --force >/dev/null 2>&1
has "doctor names the state" "bundled + docs/worker-rules.md" "$("$BRAID" doctor 2>&1)"

# A full replacement still wins, and doctor says what that costs.
printf '# Worker contract\n\nOurs, entirely.\n' >docs/worker-contract.md
DOC=$("$BRAID" doctor 2>&1)
has "a replacement is reported as one" "replaced by docs/worker-contract.md" "$DOC"
has "and the rules file as ignored" "docs/worker-rules.md is ignored" "$DOC"
slice 97-replaced low no "" "Do nothing."
"$BRAID" spawn "$D/97-replaced.md" --no-launch >/dev/null 2>&1
COMPOSED=$(cat "$(W 97-replaced)/.braid/contract.md")
has "the replacement is what is delivered" "Ours, entirely." "$COMPOSED"
hasnt "and the rules file is not" "Never migrate" "$COMPOSED"
"$BRAID" reap 97-replaced --force >/dev/null 2>&1

rm -f docs/worker-contract.md docs/worker-rules.md
DOC=$("$BRAID" doctor 2>&1)
has "with neither, doctor says bundled" "contract: bundled" "$DOC"
hasnt "and mentions no file of the project's" "worker-rules.md" "$DOC"

# --- the remote, for an agent that cannot be hooked ---------------------------

phase "the push guard"
# This shipped as documentation only: BRAID_PUSH_GUARD was a config default nothing read,
# while the README, the worker contract and three adapters all said the hook existed. For
# Codex, Cursor and generic it is the only remote protection there is, so its absence
# meant they had none at all.
git init -q --bare "$TMP/remote"
git remote add origin "$TMP/remote"
is "a worker's hooks come from .braid/" ".braid/githooks" \
    "$(git -C "$(W 02-session)" config --get core.hooksPath)"
refute "and a worker cannot push" git -C "$(W 02-session)" push origin HEAD
has "it says why" "Workers do not push" "$(git -C "$(W 02-session)" push origin HEAD 2>&1)"
is "the human's own checkout is untouched" "" "$(git config --get core.hooksPath || true)"

# --- the hooks ----------------------------------------------------------------

phase "hooks"
CTX=$(printf '{"cwd":"%s"}' "$(W 01-login)" | "$BRAID" hook session-start)
has "the contract reaches a worker" "never touch the remote" "$CTX"
has "so does its slice" "Your assigned slice" "$CTX"
is "and nothing reaches an ordinary session" "" "$(printf '{"cwd":"%s"}' "$REPO" | "$BRAID" hook session-start)"

# The Stop hook's cwd is wherever the worker last cd'd to. A worker that finished in a
# subdirectory wrote its status there, and its worktree read stale for good.
slice 95-subdir low no "" "Do nothing."
"$BRAID" spawn "$D/95-subdir.md" --no-launch >/dev/null 2>&1
mkdir -p "$(W 95-subdir)/web/app"
printf 'x\n' >"$(W 95-subdir)/web/app/page.txt"
git -C "$(W 95-subdir)" add web && git -C "$(W 95-subdir)" commit -qm "feat: page"
printf 'did it\n' >"$(W 95-subdir)/.braid/report.md"
printf 'y\n' >"$(W 95-subdir)/stray.txt"
STOP=$(printf '{"cwd":"%s/web/app"}' "$(W 95-subdir)" | "$BRAID" hook stop)
has "a stop from a subdirectory sees the whole tree" '"decision": "block"' "$STOP"
rm "$(W 95-subdir)/stray.txt"
printf '{"cwd":"%s/web/app","stop_hook_active":true}' "$(W 95-subdir)" | "$BRAID" hook stop >/dev/null
has "and writes its status at the worktree" "state=done" "$(cat "$(W 95-subdir)/.braid/status" 2>/dev/null)"
refute "and nowhere else" test -e "$(W 95-subdir)/web/app/.braid"
"$BRAID" reap 95-subdir --force >/dev/null 2>&1

# The payload is built by json.dumps, not by printf: a command containing quotes —
# `bash -lc "gh issue list"`, which is exactly the nesting the guard has to see through —
# produces invalid JSON, the hook cannot parse it, and it exits silently allowing
# everything. The test would then pass for the wrong reason.
decision() {
    python3 -c 'import json,sys; print(json.dumps({"tool_name":"Bash","cwd":sys.argv[1],"tool_input":{"command":sys.argv[2]}}))' "$1" "$2" |
        "$BRAID" hook guard-remote |
        python3 -c 'import json,sys
try: print(json.load(sys.stdin)["hookSpecificOutput"]["permissionDecision"])
except Exception: print("allow")'
}
is "a worker may not push" "deny" "$(decision "$(W 01-login)" 'git push origin HEAD')"
is "nor reach the remote through a nested shell" "deny" "$(decision "$(W 01-login)" 'bash -lc "gh issue list"')"
is "but may commit a message that mentions pushing" "allow" \
    "$(decision "$(W 01-login)" 'git commit -m "do not git push this"')"
is "the orchestrator may push its own branch" "allow" "$(decision "$REPO" 'git push origin feat/auth')"
is "and may not push the trunk under another name" "deny" "$(decision "$REPO" 'git push origin HEAD:main')"

# --- workers finish -----------------------------------------------------------

phase "workers finish"
work() {
    local slug="$1" file="$2" content="$3" report="${4:-}"
    printf '%s\n' "$content" >"$(W "$slug")/$file"
    git -C "$(W "$slug")" add -A
    git -C "$(W "$slug")" commit -qm "$slug"
    [[ -n "$report" ]] && printf '%s\n' "$report" >"$(W "$slug")/.braid/report.md"
    bash "$(W "$slug")/.braid/finish.sh" "$(W "$slug")"
}
work 01-login login.txt "login" "Added the login route."
work 02-session app.txt "one
SESSION
three" "Rewrote line two."
work 03-audit audit.txt "audit" # no report

# A dirty tree outranks a report: a rebase would lose the uncommitted work while the
# branch's history moved out from under it.
printf 'scratch\n' >"$(W 03-audit)/scratch.txt"
bash "$(W 03-audit)/.braid/finish.sh" "$(W 03-audit)"

STATUS=$("$BRAID" status 2>&1)
has "a worker that committed and reported is done" "done            agent/01-login" "$STATUS"
has "a dirty tree is reported as dirty" "dirty           agent/03-audit" "$STATUS"
rm "$(W 03-audit)/scratch.txt"
bash "$(W 03-audit)/.braid/finish.sh" "$(W 03-audit)"
has "silence is not success" "done-no-report  agent/03-audit" "$("$BRAID" status 2>&1)"

# Nobody declared these files. The overlap is computed from the diffs, during the wave.
work 03-audit app.txt "one
AUDIT
three"
has "overlap is computed from real diffs" "app.txt" "$("$BRAID" status 2>&1)"

# --- the gate -----------------------------------------------------------------

phase "the gate"
cat >>braid.sh <<'TXT'
braid_verify() { ! grep -q BROKEN "$1/app.txt"; }
TXT
git add -A
git commit -qm "chore: a gate"
check "a clean worker passes the gate" "$BRAID" verify 01-login

# --- integrating --------------------------------------------------------------

phase "integrating"
check "the first integrates cleanly" "$BRAID" integrate 01-login
check "so does the second" "$BRAID" integrate 02-session

# 03-audit rewrote the same line 02-session did. It has to stop, in place.
"$BRAID" integrate 03-audit >/dev/null 2>&1
is "a conflict exits 2" "2" "$?"
check "and leaves the rebase in the worker's worktree" \
    test -d "$(git -C "$(W 03-audit)" rev-parse --git-path rebase-merge)"
"$BRAID" integrate --continue 03-audit >/dev/null 2>&1
is "--continue refuses while files are unmerged" "1" "$?"

printf 'one\nSESSION+AUDIT\nthree\n' >"$(W 03-audit)/app.txt"
git -C "$(W 03-audit)" add app.txt
check "resolving lets it continue" "$BRAID" integrate --continue 03-audit

is "the feature branch has no merge commits" "0" "$(git log --merges --oneline | wc -l | tr -d ' ')"
has "and reads as one line of work" "03-audit" "$(git log --oneline -1)"

# --- a gate that goes red -----------------------------------------------------

phase "a merge that breaks the gate"
slice 05-bad standard no "" "Break it."
"$BRAID" spawn "$D/05-bad.md" --no-launch >/dev/null 2>&1
work 05-bad app.txt "BROKEN" "Broke it."
"$BRAID" integrate 05-bad >/dev/null 2>&1
is "a red gate after the fast-forward exits 5" "5" "$?"
check "and nothing is reaped" git show-ref --verify --quiet refs/heads/agent/05-bad
git reset --hard HEAD^ >/dev/null 2>&1

# --- braid's scratch space, forced into a branch ------------------------------

phase "a worker that committed .braid/"
# The contract tells a worker to commit everything, and `.braid/` is where that sentence
# has to stop. A worker that forces its report in puts the contract, the report and the
# command logs into the project's history, and a fast-forward keeps them there for good.
slice 06-leaky low no "" "Leak it."
"$BRAID" spawn "$D/06-leaky.md" --no-launch >/dev/null 2>&1
printf 'leak\n' >"$(W 06-leaky)/leak.txt"
printf 'Leaked.\n' >"$(W 06-leaky)/.braid/report.md"
git -C "$(W 06-leaky)" add -A
git -C "$(W 06-leaky)" add -f .braid/report.md
git -C "$(W 06-leaky)" commit -qm "06-leaky"
bash "$(W 06-leaky)/.braid/finish.sh" "$(W 06-leaky)"
"$BRAID" integrate 06-leaky >/dev/null 2>&1
is "integrating braid's own scratch space is refused" "1" "$?"
git -C "$(W 06-leaky)" rm -r -q --cached .braid
git -C "$(W 06-leaky)" commit -q --amend --no-edit
check "and once it is out of the branch, it integrates" "$BRAID" integrate 06-leaky
is "nothing under .braid/ reached the feature branch" "" "$(git ls-files -- .braid)"

# --- reaping ------------------------------------------------------------------

phase "reaping"
# The trap this exists for: `git branch -d` asks about HEAD, so reaping from the trunk
# refuses to delete a branch that is perfectly well integrated into the feature branch.
git checkout -q main
check "reaps from the trunk, against the recorded base" "$BRAID" reap 01-login
refute "the branch is gone" git show-ref --verify --quiet refs/heads/agent/01-login
check "and is recorded as landed" git show-ref --verify --quiet refs/braid/landed/01-login
check "and its report outlives it" test -s "$REPO/.braid/reports/01-login.md"

git checkout -q feat/auth
"$BRAID" reap 05-bad >/dev/null 2>&1
is "refuses to reap unintegrated work" "1" "$?"
check "--force says so and does it" "$BRAID" reap 05-bad --force

# A branch still on its cut commit is an ancestor of its base, which reap read as
# integrated: --merged removed a worker that had not made its first commit, and wrote a
# landed ref for work that never existed. And a worker still mid-turn is about to commit
# again, so neither integrate nor reap may act on it without being told to.
slice 09-fresh low no "" "Do nothing yet."
"$BRAID" spawn "$D/09-fresh.md" --no-launch >/dev/null 2>&1
"$BRAID" reap --merged >/dev/null 2>&1
check "reap --merged leaves a worker with no commits alone" test -d "$(W 09-fresh)"
refute "and records nothing as landed" git show-ref --verify --quiet refs/braid/landed/09-fresh
printf 'x\n' >"$(W 09-fresh)/fresh.txt"
git -C "$(W 09-fresh)" add fresh.txt && git -C "$(W 09-fresh)" commit -qm "09-fresh"
OUT=$("$BRAID" integrate 09-fresh 2>&1)
is "integrate refuses a worker that is still working" "1" "$?"
has "and says what to do" "braid wait" "$OUT"
OUT=$("$BRAID" reap 09-fresh 2>&1)
is "so does reap" "1" "$?"
has "and says why" "still working" "$OUT"
slice 10-capped low no "" "One too many."
OUT=$(BRAID_MAX_WORKERS=1 "$BRAID" spawn "$D/10-capped.md" 2>&1)
is "spawn by hand keeps the same ceiling wave does" "1" "$?"
has "and says how to go past it" "already running" "$OUT"
rm "$D/10-capped.md"
git -C "$(W 09-fresh)" reset -q --hard HEAD~1
bash "$(W 09-fresh)/.braid/finish.sh" "$(W 09-fresh)"
OUT=$("$BRAID" reap 09-fresh 2>&1)
has "a finished worker with no commits is not called integrated" "made no commits" "$OUT"
check "and --force drops it" "$BRAID" reap 09-fresh --force
"$BRAID" reap --merged >/dev/null 2>&1
is "reap --merged clears the wave" "0" "$(git worktree list | grep -c 'agent-')"
has "teardown can still name what it has to remove" "99-contract=99" "$(cat "$SUFFIXES")"

# --- the branch you stand on is where the instructions live -------------------

phase "a feature worktree, with the primary checkout on the trunk"
# The shape of a real run and the one nothing here exercised: the orchestrator sits on
# the feature branch in a worktree of its own while the primary checkout stays on the
# trunk. `primary_checkout` answers the same from every worktree, so braid read its
# instructions from one branch and did the work on another — a plan committed on the
# feature branch had no effect, because braid was reading an untracked copy in the
# trunk's tree, and a hook a feature added to its own braid.sh was invisible to the run
# it was written for. That run only worked by accident.
SEAT="$TMP/feat-beta"
git checkout -q main
git worktree add -q "$SEAT" -b feat/beta
cd "$SEAT" || exit 1

# A braid.sh that exists only on this branch.
cat >braid.sh <<'TXT'
: "${BRAID_AGENTS:=generic}"
braid_verify() { test -f "$1/beta-marker"; }
TXT
mkdir -p braid/features/beta
# shellcheck disable=SC2016  # the braid fence is literal text, not an expansion
printf '# %s\n\n```braid\ncomplexity: low\nsetup: no\nblocked-by: \n```\n\n## What to build\n\nb\n' \
    01-beta >braid/features/beta/01-beta.md
git add -A
git commit -qm "chore: beta brings its own braid.sh"

DOC=$("$BRAID" doctor 2>&1)
has "braid.sh comes from the branch that defines it" "$SEAT/braid.sh" "$DOC"
has "and so does the feature's directory" "$SEAT/braid/features/beta" "$DOC"
mkdir -p .claude && printf '{}\n' >.claude/settings.json
DOC=$(BRAID_AGENTS="generic claude" "$BRAID" doctor 2>&1)
check "the trunk has no hooks file of its own" test ! -f "$REPO/.claude/settings.json"
hasnt "and what this branch calls for is looked for here, not in the trunk's tree" "which is not here" "$DOC"
rm -rf .claude

"$BRAID" plan >/dev/null 2>&1
check "the plan is written where the work is" test -f "$SEAT/braid/features/beta/plan.md"
refute "and not into the trunk's tree" test -f "$REPO/braid/features/beta/plan.md"

# The gate defined on this branch is the one that runs, which is what a mid-feature hook
# is for. It fails until its marker exists, and the marker is this branch's business.
"$BRAID" verify >/dev/null 2>&1
is "the branch's own gate is the one that runs" "1" "$?"
touch "$SEAT/beta-marker"
check "and it passes once this branch says so" "$BRAID" verify

cd "$REPO" || exit 1
git worktree remove --force "$SEAT"
git branch -qD feat/beta
git checkout -q feat/auth

# --- the orchestrator's own seat ----------------------------------------------

phase "the seat an orchestrator works from"
# Workers get a .braid/ at spawn; the design and orchestrator seats got nothing, while
# the contract they run under says "anything that might take minutes goes to a file under
# .braid/". An agent told that, in a worktree with no such directory, writes
# .braid-verify-<slug>.log beside the checkout instead.
rm -rf "$REPO/.braid"
BRAID_GENERIC_CMD=true "$BRAID" orchestrate --here >/dev/null 2>&1
check "orchestrate makes one before the agent starts" test -d "$REPO/.braid"
printf 'a long test run\n' >"$REPO/.braid/verify.log"
is "and nothing in it can be committed" "" "$(git status --porcelain -- .braid 2>/dev/null)"

# --- a launcher that owns the worktree ----------------------------------------

phase "reaping under a launcher that deletes the worktree"
# This is what orca does: `launcher_forget` is `orca worktree rm --force`, which removes
# the directory. reap then ran `git worktree remove` on a path that was already gone,
# died, and never reached the `update-ref` below it — so every reap under orca lost the
# landed ref, and `braid next` reported integrated waves as never started. The comment
# above that update-ref described exactly the harm the die above it was causing.
mkdir -p "$XDG_CONFIG_HOME/braid/launchers"
# Not `rm -rf`: orca removes the worktree with git, which also deregisters it, and that
# is what makes braid's own `git worktree remove` fail with "is not a working tree". A
# plain rm leaves the admin entry behind and modern git removes it happily — simulating
# it that way passes against the broken code and proves nothing.
cat >"$XDG_CONFIG_HOME/braid/launchers/greedy.sh" <<'LAUNCHER'
launcher_available() { return 0; }
launcher_launch() { return 0; }
launcher_owns_worktree() { return 0; }
launcher_forget() {
    local wt="${1:?}" common
    common=$(git -C "$wt" rev-parse --git-common-dir 2>/dev/null) || return 0
    git -C "$(dirname "$common")" worktree remove --force "$wt" >/dev/null 2>&1 || true
}
LAUNCHER
slice 07-greedy low no "" "Its launcher owns the worktree."
BRAID_LAUNCHER=greedy "$BRAID" spawn "$D/07-greedy.md" >/dev/null 2>&1
check "a launcher from ~/.config shadows nothing and still loads" test -d "$(W 07-greedy)"
work 07-greedy greedy.txt "greedy" "Did it."
"$BRAID" integrate 07-greedy >/dev/null 2>&1
check "reap succeeds even though the tree is already gone" "$BRAID" reap 07-greedy
check "and the landed ref survived" git show-ref --verify --quiet refs/braid/landed/07-greedy
refute "the branch is gone" git show-ref --verify --quiet refs/heads/agent/07-greedy
is "and git is not left advertising a worktree that vanished" "0" \
    "$(git worktree list | grep -c 'agent-07-greedy')"

# --- a worker whose CLI never exits -------------------------------------------

phase "a worker whose CLI never exits"
# The interactive Codex seat finishes its turn and waits for the next prompt, so nothing
# exits, finish.sh never runs, and a finished worker and a thinking one were the same
# silence for twenty minutes. Codex writes the difference down in its own session file.
# This stands one up, shaped like the real ones, and watches status follow it — a real
# Codex is the one thing that cannot be launched here.
slice 08-open low no "" "Keep the CLI open."
"$BRAID" spawn "$D/08-open.md" --no-launch >/dev/null 2>&1
printf codex >"$(W 08-open)/.braid/agent"
ROLLOUT="$HOME/.codex/sessions/2026/10/12/rollout-08-open.jsonl"
mkdir -p "$(dirname "$ROLLOUT")"
printf '{"type":"session_meta","payload":{"id":"08-open-thread","cwd":"%s","thread_source":"user"}}\n' \
    "$(W 08-open)" >"$ROLLOUT"
# Stamped ahead of the clock, so each turn is newer than any status written before it.
turn() {
    python3 -c 'import json, sys, time
stamp = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() + int(sys.argv[2])))
print(json.dumps({"timestamp": stamp, "type": "event_msg", "payload": {"type": sys.argv[1]}}))' \
        "$1" "$2" >>"$ROLLOUT"
}
turn task_started 10
has "a turn that started is working" "working         agent/08-open" "$("$BRAID" status 2>&1)"
"$BRAID" wait --timeout 1 >/dev/null 2>&1
is "and wait keeps waiting on it" "3" "$?"
turn task_complete 20
has "a turn that ended with nothing to show is done-no-report" \
    "done-no-report  agent/08-open" "$("$BRAID" status 2>&1)"
printf 'open\n' >"$(W 08-open)/open.txt"
git -C "$(W 08-open)" add -A
git -C "$(W 08-open)" commit -qm "08-open"
printf 'Kept it open.\n' >"$(W 08-open)/.braid/report.md"
has "and done once it committed and reported, with nothing having exited" \
    "done            agent/08-open" "$("$BRAID" status 2>&1)"
check "so wait returns" "$BRAID" wait --timeout 1
# A correction sent to a finished worker. status says done and would go on saying it.
bash "$(W 08-open)/.braid/finish.sh" "$(W 08-open)"
turn task_started 30
has "a new turn after a recorded done is working again" \
    "working         agent/08-open" "$("$BRAID" status 2>&1)"
printf 'more\n' >"$(W 08-open)/open.txt"
turn turn_aborted 40
has "an interrupted turn with uncommitted work is dirty" \
    "dirty           agent/08-open" "$("$BRAID" status 2>&1)"
# Reaped, its session is archived: the desktop app lists every session the CLI wrote, and
# every worker of every wave stayed there as an unread chat.
mkdir -p "$TMP/codex-stub"
cat >"$TMP/codex-stub/codex" <<'SH'
#!/bin/sh
[ "$1" = archive ] && printf '%s\n' "$2" >>"$ARCHIVED"
exit 0
SH
chmod +x "$TMP/codex-stub/codex"
PATH="$TMP/codex-stub:$PATH" ARCHIVED="$TMP/archived" "$BRAID" reap 08-open --force >/dev/null 2>&1
is "and once reaped, its session is archived" "08-open-thread" "$(cat "$TMP/archived" 2>/dev/null)"
rm -rf "$HOME/.codex" "$TMP/codex-stub"

# --- an id that is not its own slug -------------------------------------------

phase "a slice whose id and branch name differ"
# With files the two are the same string, so nothing here ever exercised them being
# different. With a tracker they are not: the plan says `2`, the branch is
# `agent/2-add-a-licence`. Two bugs lived in that gap — spawn recorded the branch slug as
# the id, and reap read the id after deleting the worktree it lived in — and between them
# a wave that had been built, integrated and reaped read as never started.
slice 42 low no "" "An id that is not a filename."
mv "$D/42.md" "$D/42-with-a-long-title.md"
"$BRAID" spawn "$D/42-with-a-long-title.md" --no-launch >/dev/null 2>&1
is "the branch takes the readable name" "agent/42-with-a-long-title" \
    "$(git -C "$(W 42-with-a-long-title)" rev-parse --abbrev-ref HEAD)"
work 42-with-a-long-title done.txt "done" "Did it."
# next prints the id, so the id is what gets pasted into the commands it suggests — and
# verify and integrate looked for a worktree called agent-42, which never existed.
check "verify takes the id next printed" "$BRAID" verify 42
check "and still the whole slug" "$BRAID" verify 42-with-a-long-title
check "integrate takes the id" "$BRAID" integrate 42
check "reap takes the id" "$BRAID" reap 42
check "and the landed marker uses the id the plan knows" \
    git show-ref --verify --quiet "refs/braid/landed/42-with-a-long-title"

# --- where the guidance used to stop ------------------------------------------

phase "what this house does before there are slices"
# braid owns none of grilling, specs or ticket cutting, and never will. It was also not
# naming them, so `braid next` with no slices said "braid has no opinion about how" and
# then opened a blank session — guidance that stops exactly where somebody needs it.
BEFORE=$("$BRAID" next 2>&1)
git checkout -q -b feat/unplanned
NEXT=$("$BRAID" next 2>&1)
has "with nothing named, it still opens the seat" "braid design" "$NEXT"
hasnt "and invents no process" "→ /braid-plan" "$NEXT"

cat >>braid.sh <<'TXT'
: "${BRAID_DESIGN_STEPS:=/grilling /to-spec /to-tickets}"
TXT
NEXT=$("$BRAID" next 2>&1)
has "named, it says what this repository actually runs" "/grilling /to-spec /to-tickets" "$NEXT"
has "and where that ends, as this seat's agent names it" "→  the braid-plan skill" "$NEXT"
has "doctor lists it with the rest of the configuration" "design steps: /grilling" \
    "$("$BRAID" doctor 2>&1)"
# Said to the person, never put into the agent's prompt. Naming a process is not carrying
# one, and the prompt is exactly where that line would be crossed — so the assertion has
# to separate the two streams, or it passes for the wrong reason.
PROMPT=$(BRAID_GENERIC_CMD='echo {prompt}' "$BRAID" design "the payments flow" 2>/dev/null)
NOTES=$(BRAID_GENERIC_CMD='echo {prompt}' "$BRAID" design "the payments flow" 2>&1 >/dev/null)
has "the prompt is what you asked for" "the payments flow" "$PROMPT"
has "design names the steps to the person" "/grilling" "$NOTES"
hasnt "and never into the agent's prompt" "/grilling" "$PROMPT"
git checkout -q -- braid.sh
git checkout -q feat/auth
has "and none of this disturbed a feature that has slices" "wave 1" "$BEFORE"

# --- slices in a tracker -------------------------------------------------------

phase "a feature whose slices are issues"
# A stub tracker, not a network. It answers the four calls braid makes and records what
# it was told, which tests the side braid owns; whether the real gh's JSON still has this
# shape is the one thing it cannot say, exactly as the simulated worker cannot test an
# agent. Saying "this needs gh, so it cannot be tested" was wrong: it needs *a* gh.
GH="$TMP/tracker"
mkdir -p "$GH/bin"
cat >"$GH/bin/gh" <<'FAKEGH'
#!/usr/bin/env bash
# issues live as $GH_STATE/<n>.{title,body,children}
set -uo pipefail
[[ "${1:-}" == auth ]] && exit 0
[[ "${1:-}" == issue ]] || exit 1
shift
verb="$1"
shift
number="$1"
shift
json=""
jq=""
bodyfile=""
while [[ $# -gt 0 ]]; do
    case "$1" in
        --json)
            json="$2"
            shift 2
            ;;
        --jq | -q)
            jq="$2"
            shift 2
            ;;
        --body-file)
            bodyfile="$2"
            shift 2
            ;;
        *) shift ;;
    esac
done
case "$verb" in
    edit)
        [[ -n "$bodyfile" ]] || exit 1
        cp "$bodyfile" "$GH_STATE/$number.body"
        ;;
    view)
        [[ -f "$GH_STATE/$number.body" ]] || exit 1
        case "$json" in
            *subIssues*) cat "$GH_STATE/$number.children" 2>/dev/null ;;
            *body*)
                if [[ -n "$jq" ]]; then
                    cat "$GH_STATE/$number.body"
                else
                    python3 -c 'import json,sys
n,t,b=sys.argv[1:4]
print(json.dumps({"number":int(n),"title":t,"body":open(b).read(),"url":"https://x/"+n}))' \
                        "$number" "$(cat "$GH_STATE/$number.title")" "$GH_STATE/$number.body"
                fi
                ;;
            *title*) cat "$GH_STATE/$number.title" ;;
            *) exit 1 ;;
        esac
        ;;
    *) exit 1 ;;
esac
FAKEGH
chmod +x "$GH/bin/gh"
export GH_STATE="$GH/state"
mkdir -p "$GH_STATE"

issue() { # number title body children
    printf '%s' "$2" >"$GH_STATE/$1.title"
    printf '%s' "$3" >"$GH_STATE/$1.body"
    printf '%s' "${4:-}" >"$GH_STATE/$1.children"
}
# shellcheck disable=SC2016  # the braid fence is literal text, not an expansion
SLICEBODY='```braid
complexity: standard
setup: no
```

## What to build

A thing.'
issue 100 "Payments" "The PRD, written by a person. This paragraph is the point of the issue." "101
102"
issue 101 "Take a payment" "$SLICEBODY"
issue 102 "Refund a payment" "$SLICEBODY"

git checkout -q -b feat/payments
export PATH="$GH/bin:$PATH" BRAID_SLICE_SOURCE=github

# A flag accepted and quietly ignored is how a flag becomes folklore.
OUT=$(BRAID_SLICE_SOURCE=files "$BRAID" plan --prd 100 2>&1)
has "--prd is refused where there is no PRD issue to name" "BRAID_SLICE_SOURCE=github" "$OUT"

"$BRAID" plan --prd 100 >/dev/null 2>&1
BODY=$(cat "$GH_STATE/100.body")
has "the schedule is written into the PRD issue" "wave 1: 101, 102" "$BODY"
# The fence used to carry `prd: #100`, which inside issue #100 says nothing, and which
# nothing read once the pointer moved to disk.
hasnt "and carries no pointer back to itself" "prd: #100" "$BODY"
has "and the PRD it was written under survives it" "written by a person" "$BODY"
has "the sections only the plan can hold are added once" "## Contracts" "$BODY"
refute "and no plan.md is left in the repository" test -f braid/features/payments/plan.md

# Said once. The pointer is what makes every later command able to find the plan at all.
has "the PRD number is remembered" "100" "$(cat .braid/prd-payments)"
has "so next finds the schedule without being told again" "wave 1" "$("$BRAID" next 2>&1)"

# Re-running rewrites the fence and nothing else — the same guarantee as with files.
printf '%s\n' "$BODY" | sed 's/^<Only what spans.*/The token shape is shared./' \
    >"$GH_STATE/100.body"
"$BRAID" plan >/dev/null 2>&1
BODY=$(cat "$GH_STATE/100.body")
has "a re-run keeps what a person wrote in Contracts" "The token shape is shared." "$BODY"
is "and does not append a second pair of headings" "1" \
    "$(printf '%s\n' "$BODY" | grep -c '^## Contracts')"
has "while the fence itself is rewritten" "wave 1: 101, 102" "$BODY"

git checkout -q feat/auth
unset BRAID_SLICE_SOURCE GH_STATE
PATH="${PATH#"$GH/bin:"}"
export PATH

# --- what next ----------------------------------------------------------------

phase "what next"
NEXT=$("$BRAID" next 2>&1)
has "wave 1 reads as done" "3 done" "$NEXT"
has "wave 2 does not read as done" "1 todo" "$NEXT"
has "and it says to run it" "braid wave 2" "$NEXT"

# --- a feature that is finished -----------------------------------------------

phase "what outlives every worker"
# braid_teardown is per worker, and a resource shared by all of a feature's `setup: yes`
# workers must survive every one of their reaps — the next serialized worker is cut from
# a tree that already holds the previous one's migrations. So it comes down here, once.
info_hook() { "$BRAID" doctor 2>&1 | grep 'braid_teardown_feature'; }
has "undefined, doctor says so" "braid_teardown_feature is a no-op" "$(info_hook)"
# The other project hook that arrived with it, and the reason doctor lists them at all:
# a hook braid does not know about is a hook nobody can tell is being ignored.
has "and lists the slice filter beside it" "braid_slice_launchable is a no-op" \
    "$("$BRAID" doctor 2>&1)"

export MARK="$TMP/torn-down"
cat >>braid.sh <<'TXT'
braid_teardown_feature() { printf '%s %s\n' "$2" "$3" >"$MARK"; }
TXT
git add -A
git commit -qm "chore: a feature teardown"
has "defined, doctor says so" "braid_teardown_feature defined" "$(info_hook)"

# Finish the feature: wave 2 is the last slice, and only a landed feature can be torn down.
"$BRAID" spawn "$D/04-e2e.md" --no-launch >/dev/null 2>&1
work 04-e2e e2e.txt "e2e" "Drove it."
"$BRAID" integrate 04-e2e >/dev/null 2>&1
"$BRAID" reap 04-e2e >/dev/null 2>&1
NEXT=$("$BRAID" next 2>&1)
has "next says to open the PR" "open the PR" "$NEXT"
has "and then to tear the feature down" "braid reap --feature" "$NEXT"

# A worker still off the branch is the one case that must refuse before anything else:
# the hook would undo what that worker is still using.
slice 06-late low no "" "Still going."
"$BRAID" spawn "$D/06-late.md" --no-launch >/dev/null 2>&1
OUT=$("$BRAID" reap --feature 2>&1)
is "refuses while a worker is still off the branch" "1" "$?"
has "and says what to run first" "braid reap --merged" "$OUT"
"$BRAID" reap 06-late --force >/dev/null 2>&1

OUT=$("$BRAID" reap --feature 2>&1)
is "refuses while the feature is not in the trunk" "1" "$?"
has "and says how much is not there yet" "not in main" "$OUT"
refute "having torn nothing down" test -f "$MARK"
check "the landed refs are untouched" git show-ref --verify --quiet refs/braid/landed/01-login

git checkout -q main
git merge -q --ff-only feat/auth
git checkout -q feat/auth
check "once it is in the trunk, it just runs" "$BRAID" reap --feature
is "the hook gets the feature and its trunk" "auth main" "$(cat "$MARK")"
refute "and the feature's landed refs are gone" \
    git show-ref --verify --quiet refs/braid/landed/01-login
refute "all of them" git show-ref --verify --quiet refs/braid/landed/42-with-a-long-title

# Ahead of the trunk again — the same refusal, and what --force costs.
rm -f "$MARK"
git commit -q --allow-empty -m "chore: after the merge"
"$BRAID" reap --feature >/dev/null 2>&1
is "ahead of the trunk again, it refuses again" "1" "$?"
check "--force does it anyway" "$BRAID" reap --feature --force
check "and the hook ran" test -f "$MARK"

# A repository that never defined the hook still gets its refs cleaned.
rm -f "$MARK"
grep -v braid_teardown_feature braid.sh >braid.sh.new && mv braid.sh.new braid.sh
git add -A
git commit -qm "chore: drop the feature teardown"
OUT=$("$BRAID" reap --feature --force 2>&1)
is "with no hook it still succeeds" "0" "$?"
has "and says there was nothing of the project's to undo" "no braid_teardown_feature" "$OUT"
refute "and ran nothing" test -f "$MARK"

echo
printf '%d passed, %d failed\n' "$PASS" "$FAIL"
echo
[[ "$FAIL" -eq 0 ]]
