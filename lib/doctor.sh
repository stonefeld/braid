#!/usr/bin/env bash
# Check this machine can actually run a wave, before it is halfway through one.
#
#   braid doctor
#
# Nothing here is fatal on its own — it prints what is true and what that costs. The
# exit status is non-zero only for something that would stop a spawn outright.
#
# It resolves things rather than reporting conclusions. "agent: claude" is not an
# answer to "why did it launch Claude"; the supported list, what is installed, what you
# preferred, and which of those won, is.

set -uo pipefail

# shellcheck source=agent.sh
source "$BRAID_HOME/lib/agent.sh"
# shellcheck source=launcher.sh
source "$BRAID_HOME/lib/launcher.sh"
# shellcheck source=worker.sh
source "$BRAID_HOME/lib/worker.sh"
# shellcheck source=contract.sh
source "$BRAID_HOME/lib/contract.sh"
# shellcheck source=source.sh
source "$BRAID_HOME/lib/source.sh"

# This command takes no flag, which is different from ignoring what it is handed: a
# command that ignores its arguments cannot tell you it has none, and answers --help by
# running.
while [[ $# -gt 0 ]]; do
    case "$1" in
        -h | --help)
            braid_help "$0"
            exit 0
            ;;
        *) die "unknown argument: $1 — this command takes none" ;;
    esac
done

FATAL=0
fail() {
    bad "$*"
    FATAL=1
}

echo
echo "braid $(braid_version)"
echo

git rev-parse --git-dir >/dev/null 2>&1 || {
    fail "not inside a git repository — braid is worktrees"
    exit 1
}

# --- the machine --------------------------------------------------------------

echo "machine"
case "$(uname -s)" in
    Darwin | Linux) ok "$(uname -s) $(uname -m)" ;;
    MINGW* | MSYS* | CYGWIN*) fail "$(uname -s) — braid needs WSL2 on Windows" ;;
    *) meh "$(uname -s) — untested" ;;
esac
info "bash $(bash --version | head -1 | sed -E 's/.*version ([0-9.]+).*/\1/'), /bin/bash $(/bin/bash --version | head -1 | sed -E 's/.*version ([0-9.]+).*/\1/')"

# The two versions that are requirements rather than trivia. Stating a minimum in the
# README that nothing checks is the same decorative protection a `files:` field would
# have been — so it is checked here, and it is the only place braid version-gates
# anything: git's and python's own CLIs are stable in a way a third party's JSON is not.
PYTHON_VERSION=$(python3 --version 2>&1 | awk '{print $2}')
if python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' 2>/dev/null; then
    info "python3 $PYTHON_VERSION"
else
    fail "python3 $PYTHON_VERSION — the hooks need 3.9 or newer (builtin generic annotations)"
fi

GIT_VERSION=$(git --version | awk '{print $3}')
if [[ "$(printf '%s\n2.20\n' "${GIT_VERSION%%[!0-9.]*}" | sort -t. -k1,1n -k2,2n | head -1)" == 2.20 ]]; then
    info "git $GIT_VERSION"
else
    meh "git $GIT_VERSION — 2.20+ is needed for the per-worktree push guard; workers would have none"
fi
# What it was installed from, not just what it calls itself. A VERSION of 0.1.0 says
# nothing about whether this came from the v0.1.0 tag or from main a week later.
ENGINE_REF=$(cat "$BRAID_HOME/REF" 2>/dev/null || echo unknown)
# A release tag exactly, not merely something starting with v: `git describe` answers
# v0.1.0-6-gabc1234-dirty for a working copy six commits past the tag, and calling that
# a release is the confusion this line exists to remove.
if [[ "$ENGINE_REF" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    info "engine: $BRAID_HOME (from $ENGINE_REF)"
elif [[ "$ENGINE_REF" == unknown ]]; then
    info "engine: $BRAID_HOME (installed before braid recorded where from)"
else
    meh "engine: $BRAID_HOME (from $ENGINE_REF — not a release)"
fi
echo

# --- integrity ----------------------------------------------------------------

# Files that differ from what the installer delivered. Not an error — editing the engine
# in place is a legitimate thing to do while something is broken — but upgrade will
# replace them, so it has to be visible before then.
echo "integrity"
if [[ -f "$BRAID_HOME/manifest" ]]; then
    changed=$(
        cd "$BRAID_HOME" || exit 0
        while read -r want file; do
            [[ -n "$file" ]] || continue
            [[ "$want" == unhashed ]] && continue
            got=$(shasum -a 256 "$file" 2>/dev/null | cut -d' ' -f1 ||
                sha256sum "$file" 2>/dev/null | cut -d' ' -f1)
            [[ "$got" == "$want" ]] || printf '%s\n' "$file"
        done <manifest
    )
    if [[ -z "$changed" ]]; then
        ok "engine matches what was installed"
    else
        meh "edited since install — braid upgrade will ask before replacing:"
        printf '%s\n' "$changed" | sed 's/^/          /'
    fi
else
    meh "no manifest — upgrade cannot tell your edits from a delivery"
fi
echo

# --- the repository -----------------------------------------------------------

braid_config
CHECKOUT=$(primary_checkout)
BRANCH=$(current_branch)

echo "repository"
ok "checkout: $CHECKOUT"
if is_protected_branch "$BRANCH"; then
    meh "on '$BRANCH' — spawn refuses to cut workers from the trunk; make a feature branch"
elif is_worker_branch "$BRANCH"; then
    meh "on '$BRANCH' — this is a worker's seat, not an orchestrator's"
else
    ok "on '$BRANCH' — workers would be cut from here"
fi
git -C "$CHECKOUT" rev-parse HEAD >/dev/null 2>&1 || fail "no commits yet"
echo

echo "configuration"
if [[ -f "$_BRAID_PROJECT_FILE" ]]; then
    ok "braid.sh: $_BRAID_PROJECT_FILE"
else
    meh "no braid.sh — no provisioning and no gate. Fine for a first spawn."
fi
for hook in provision verify teardown teardown_feature slice_launchable; do
    if braid_overridden "braid_$hook"; then
        ok "braid_$hook defined"
    else
        info "braid_$hook is a no-op"
    fi
done

# The launch hook is not a no-op seam like the five above — it is absent or it is a
# replacement — and which of its two forms a project wrote decides what a detached worker
# runs. One form covers both paths, which is right until the replacement is itself a TUI:
# braid hands it to a launcher with no terminal and the worker hangs with no output.
if declare -F braid_agent_command_headless >/dev/null; then
    ok "braid_agent_command: both forms defined"
elif declare -F braid_agent_command >/dev/null; then
    meh "braid_agent_command replaces both launches — add braid_agent_command_headless if it opens a TUI"
fi

# What braid would make now, against what is here. The filesystem is derived from the
# configuration, so the two disagreeing means somebody changed an answer and nothing has
# acted on it yet — which is `braid init`, and which is silent about everything that
# already matches.
#
# Looked for beside the braid.sh that asked for it, which is the branch you stand on: a
# feature that brings its own braid.sh was told its scaffolding was missing from the trunk.
DRIFT=""
HERE=$(current_worktree)
case " $BRAID_AGENTS " in
    *" claude "*) [[ -f "$HERE/.claude/settings.json" ]] || DRIFT="$DRIFT .claude/settings.json" ;;
esac
if [[ "$BRAID_SLICE_SOURCE" == files && ! -d "$HERE/$BRAID_FEATURES_DIR" ]]; then
    DRIFT="$DRIFT $BRAID_FEATURES_DIR/"
fi
[[ -z "$DRIFT" ]] ||
    meh "this configuration calls for$DRIFT, which is not here — braid init makes it"

# Transitional. This block and its test go together, in the release after nobody has a
# braid.sh old enough to hold one of these names.
#
# A rename here is a rename: nothing is aliased, because an alias is a name people come
# to depend on and then cannot be taken away — you end up maintaining both. What a removed
# name gets instead is this. The list is data and deletes in one block; an alias is
# behaviour and never does.
#
# Only names somebody plausibly wrote. The ones that became BRAID_RUN_* were outputs
# nobody set, and reporting those would cost this report the thing that makes it worth
# reading.
# `env` rather than the shell: braid.sh has already been sourced by the time this runs,
# and its `:=` assignments would otherwise read as somebody's environment. Only an export
# survives into env, which is exactly the distinction being reported.
EXPORTED=$(env)
# The machine file is read as data and only what a machine may say is applied. Anything
# else in it does nothing, and a file that does nothing silently is the reason this line
# exists.
MACHINE_FILE="${XDG_CONFIG_HOME:-$HOME/.config}/braid/config"
while IFS='|' read -r refused why; do
    [[ -n "$refused" ]] || continue
    meh "$MACHINE_FILE: $refused $why"
done <<<"$_BRAID_MACHINE_REFUSED"

while IFS='|' read -r gone instead; do
    [[ -n "$gone" ]] || continue
    where=""
    grep -q "^$gone=" <<<"$EXPORTED" && where="the environment"
    if [[ -f "$_BRAID_PROJECT_FILE" ]] &&
        grep -qE "(^|[^A-Za-z0-9_])$gone([^A-Za-z0-9_]|$)" "$_BRAID_PROJECT_FILE"; then
        where="${where:+$where and }$(basename "$_BRAID_PROJECT_FILE")"
    fi
    [[ -n "$where" ]] || continue
    meh "$gone is set in $where, and nothing reads it — $instead"
done <<'DEAD'
BRAID_PERMISSION_MODE|it is BRAID_CLAUDE_PERMISSION_MODE now
BRAID_AGENT_ARGS|it is BRAID_CODEX_ARGS now
BRAID_APPROVAL_POLICY|it is BRAID_CODEX_APPROVAL_POLICY now
BRAID_AGENT_CMD|it is BRAID_GENERIC_CMD now
BRAID_PORT_BASE|braid assigns no ports; braid_provision derives what it needs from worker_suffix
BRAID_PORT_RANGE|braid assigns no ports; braid_provision derives what it needs from worker_suffix
BRAID_NAME|nothing read it, so nothing replaces it
DEAD

# Which of the three states this repository's worker contract is in. A replacement is
# not wrong, but it is the one state where nothing braid ships afterwards reaches the
# workers here, and that is worth saying out loud once a release.
case "$(contract_state "$CHECKOUT")" in
    replaced)
        line="contract: replaced by docs/worker-contract.md — upgrades will not reach it"
        [[ -n "$(contract_rules "$CHECKOUT")" ]] && line="$line; docs/worker-rules.md is ignored"
        meh "$line"
        ;;
    bundled+rules)
        ok "contract: bundled + docs/worker-rules.md ($(wc -l <"$(contract_rules "$CHECKOUT")" | tr -d " ") lines)"
        ;;
    *) ok "contract: bundled" ;;
esac
info "worktrees: $BRAID_WORKTREE_ROOT"
# Resolved, not the setting. braid.sh and a feature's files are read from the branch you
# are standing on; refs and the worktree registry come from the primary checkout. When
# those two are different directories, saying which is which is the whole point.
info "features:  $(slice_dir "$(branch_slug "$BRANCH")")"
info "capacity:  $BRAID_MAX_WORKERS workers at once"
info "protected: $BRAID_PROTECTED_BRANCHES"
if [[ -n "${BRAID_DESIGN_STEPS:-}" ]]; then
    ok "design steps: $BRAID_DESIGN_STEPS → $(seat_skill design braid-plan)"
else
    info "design steps: none named — braid design opens a seat and says nothing else"
fi
if [[ -n "${BRAID_WORKER_IGNORE:-}" ]]; then
    ok "worker ignores: $(printf '%s' "$BRAID_WORKER_IGNORE" | grep -c . | tr -d ' ') patterns, per worktree"
else
    info "worker ignores: none — a worker's own build output is the project's .gitignore to handle"
fi
echo

# --- agents -------------------------------------------------------------------

# Where slices come from is as much a precondition for a wave as an agent is: with a
# tracker, a `plan` that cannot read its PRD is a wave that does not start.
if [[ "$BRAID_SLICE_SOURCE" == github ]]; then
    if ! command -v gh >/dev/null 2>&1; then
        fail "slices: github, but gh is not installed"
    elif gh auth status >/dev/null 2>&1; then
        ok "slices: github, gh authenticated"
    else
        fail "slices: github, but gh cannot reach it or is not logged in (gh auth status)"
    fi
else
    ok "slices: files, under $BRAID_FEATURES_DIR/"
fi
echo

echo "agents"
info "supported here: $BRAID_AGENTS   ($_BRAID_PROJECT_FILE)"
# Versions, not only names. The flag probes further down compare what an adapter sets
# against the installed CLI's own --help, and when one disagrees the CLI's version is the
# first thing worth knowing — every other dependency on this report already carries one.
# Asked of the adapter in a subshell, which is where a CLI's own spelling of `--version`
# belongs.
doctor_agent_versions() {
    local name version out=""
    for name in $(agents_installed); do
        # shellcheck disable=SC1090  # one adapter, resolved at runtime
        version=$( ( source "$(agent_file "$name")" && agent_version ) 2>/dev/null )
        out="$out, $name${version:+ $version}"
    done
    printf '%s' "${out:-, none}"
}
info "installed:      $(doctor_agent_versions | cut -c3-)"

# Print a cost row only after checking it exactly as a launch would. Kept in a command
# substitution because agent_load sources one adapter's generic function names; loading
# another row in the doctor process would leave the previous adapter behind.
# As wide as the longest adapter braid ships, measured rather than typed: this column
# was sized before an id of twelve characters existed, and a truncated agent name in a
# table about which agent runs what is the one word that had to survive.
AGENT_W=$(agents_shipped | tr ' ' '\n' | awk '{ if (length > m) m = length } END { print m }')

doctor_cost_row() {
    local seat="${1:?seat}" label="${2:?label}" level="${3:-}" model effort
    agent_load "$seat"
    if [[ "$seat" == work ]]; then
        model=$(agent_complexity "$level")
        effort=$(agent_complexity_effort "$level")
    else
        model=$(agent_model "$seat")
        effort=$(agent_effort "$seat")
    fi
    agent_check_model "$model"
    agent_check_effort "$effort"
    printf "  %sok%s    %-12s %-${AGENT_W}s via %-24s %s  effort: %s\n" \
        "$_C_GREEN" "$_C_OFF" "$label" "$BRAID_RUN_AGENT" "$BRAID_RUN_AGENT_REASON" \
        "${model:-(the CLI chooses)}" "${effort:-(the CLI chooses)}"
}

for seat in design orchestrate; do
    if resolved=$( (agent_resolve "$seat") 2>/dev/null ) && [[ -n "$resolved" ]]; then
        if row=$(doctor_cost_row "$seat" "$seat"); then
            printf '%s\n' "$row" >&2
        else
            fail "$seat cost configuration is invalid"
        fi
    else
        fail "$seat: no usable agent"
    fi
done

# Work has no single cost: each slice complexity resolves independently. Showing only
# standard hides the two rows where repositories most often change their spend.
if resolved=$( (agent_resolve work) 2>/dev/null ) && [[ -n "$resolved" ]]; then
    for level in low standard high; do
        if row=$(doctor_cost_row work "$level" "$level"); then
            printf '%s\n' "$row" >&2
        else
            fail "$level complexity cost configuration is invalid"
        fi
    done
else
    fail "work: no usable agent"
fi

# Flags whose upstream names can move. If one is renamed, every worker in a wave dies at
# launch, and the cause is one line inside a log nobody is reading yet.
CONFIGURED_EFFORTS="${BRAID_EFFORT_DESIGN:-}${BRAID_EFFORT_ORCHESTRATE:-}"
CONFIGURED_EFFORTS="$CONFIGURED_EFFORTS${BRAID_EFFORT_LOW:-}"
CONFIGURED_EFFORTS="$CONFIGURED_EFFORTS${BRAID_EFFORT_STANDARD:-}${BRAID_EFFORT_HIGH:-}"
for name in $BRAID_AGENTS; do
    agent_usable "$name" || continue
    (
        # shellcheck disable=SC1090
        source "$(agent_file "$name")"
        # An adapter naming a closed set refuses anything outside it; one naming none
        # accepts whatever it is handed and lets the API refuse it. Both are correct and
        # they are not the same, so the difference is said rather than discovered when a
        # name braid accepted comes back rejected several minutes later.
        if [[ -n "$(agent_models)" ]]; then
            info "$name model names: checked against $(agent_models)"
        else
            info "$name model names: unchecked — its CLI decides"
        fi

        # Absent is reported rather than skipped, the way the effort branch below already
        # does it: an adapter braid cannot probe is a thing to know before a wave, and
        # silence reads the same as a pass.
        if ! declare -F agent_auto_mode_probe >/dev/null; then
            info "$name unattended mode: $(agent_auto_mode) — braid cannot check it"
        elif agent_auto_mode_probe; then
            ok "$name unattended mode: $(agent_auto_mode)"
        else
            meh "$name does not seem to accept '$(agent_auto_mode)' — workers would die at launch"
        fi
        # What stands between the CLI and its first turn here, where the adapter knows of
        # something: a worker that waits for a person in a panel is the slowest failure
        # a wave has, and the one check that cannot be made by looking at --help.
        if declare -F agent_checkout_probe >/dev/null; then
            if standing=$(agent_checkout_probe "$CHECKOUT"); then
                ok "$name $standing"
            else
                meh "$name $standing"
            fi
        fi
        if [[ -n "$CONFIGURED_EFFORTS" ]]; then
            if ! declare -F agent_effort_mode >/dev/null; then
                meh "$name has no reasoning effort support — configured efforts would fail"
            elif ! declare -F agent_effort_probe >/dev/null; then
                meh "$name reasoning effort support cannot be probed"
            elif agent_effort_probe; then
                ok "$name reasoning effort: $(agent_effort_mode)"
            else
                meh "$name does not seem to accept '$(agent_effort_mode)' — configured efforts would fail"
            fi
        fi
    ) >&2
done
echo

# --- launchers ----------------------------------------------------------------

echo "launchers"
ade=$(current_ade)
if [[ -n "$ade" ]]; then
    ok "you are inside $ade — workers go there, and a failure there is fatal"
else
    info "no ADE marked this terminal — braid will pick from what is running"
fi
[[ "${BRAID_LAUNCHER:-auto}" != auto ]] && info "pinned: BRAID_LAUNCHER=$BRAID_LAUNCHER"
for name in orca herdr tmux detached; do
    file=$(launcher_file "$name") || continue
    mine=""
    [[ "$file" == "$BRAID_HOME"/* ]] || mine=" (yours: $file)"
    if ( launcher_load "$name" && launcher_available ) 2>/dev/null; then
        ok "$name$mine"
    else
        info "$name unavailable$mine"
    fi
done
echo

# --- workers ------------------------------------------------------------------

echo "workers"
count=0
while read -r worktree; do
    [[ -n "$worktree" ]] || continue
    count=$((count + 1))
done < <(worker_worktrees mine 2>/dev/null)
if [[ "$count" -eq 0 ]]; then
    ok "none off $BRANCH"
else
    meh "$count already off $BRANCH — braid status, and reap them before a new wave"
fi
echo

[[ "$FATAL" -eq 0 ]] || {
    warn "something above would stop a spawn"
    exit 1
}
