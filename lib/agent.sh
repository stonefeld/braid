#!/usr/bin/env bash
# Which agent runs each seat, and with which model and reasoning effort.
#
# braid assumes only this much of an agent: it starts, it works in the directory it was
# started in, and it exits. Everything past that is per-agent and lives in
# lib/agents/<name>.sh, which is why those files are thirty lines and why an agent
# released next year works without a change here.
#
# Two facts are kept apart on purpose:
#
#   which agents are installed   a fact about this machine
#   which agents are supported   a decision this repository made and committed
#
# Detecting PATH and writing the winner into a committed file is how one person's
# laptop ends up configuring a team, so braid reports the first and obeys the second.

[[ -n "${_BRAID_AGENT_SH:-}" ]] && return 0
_BRAID_AGENT_SH=1

# shellcheck source=settings.sh
source "$BRAID_HOME/lib/settings.sh"

# --- seats --------------------------------------------------------------------

# design       grilling, planning — the expensive seat, used briefly
# orchestrate  judging other agents' work and integrating it
# work         implementing one slice
#
# Tiers are named by seat rather than by brand so vendor-specific model names stay in an
# adapter or repository config. A worker's slice declares complexity; that selects its
# model and effort without putting either vendor-shaped value in the slice.
seat_var() {
    printf 'BRAID_%s_%s' "${1:?prefix}" "$(printf '%s' "${2:?seat}" | tr '[:lower:]-' '[:upper:]_')"
}

# --- resolution ---------------------------------------------------------------

agent_installed() {
    command -v "${1:?agent}" >/dev/null 2>&1
}

# Whether this machine could run an adapter — asked of the adapter, which is the only
# thing that knows. For most it is "is my binary on PATH"; for `generic` it is "have I
# been given a command", which is the same question wearing different clothes.
#
# In a subshell, because sourcing an adapter brings its agent_* names and its own
# `: "${VAR:=…}"` defaults with it, and this is asked of every candidate in BRAID_AGENTS
# before one of them is chosen.
agent_usable() {
    local name="${1:?agent}" file
    file=$(agent_file "$name") || return 1
    (
        # shellcheck disable=SC1090  # one adapter, resolved at runtime
        source "$file"
        agent_available
    )
}

agent_supported() {
    local name="${1:?agent}" candidate
    for candidate in $BRAID_AGENTS; do
        [[ "$candidate" == "$name" ]] && return 0
    done
    return 1
}

# The agent for a seat, and why. Prints "<name> <reason>"; the reason is what doctor
# shows, because "why did it launch Claude" should not cost half an hour of reading
# shell.
#
#   1  BRAID_AGENT_<SEAT>            this seat, this session (or --agent)
#   2  BRAID_AGENT                   every seat, this session
#   3  ~/.config/braid/config        this machine          (sourced by braid_config)
#   4  BRAID_AGENTS, first usable    this repository, in order
#   5  error
agent_resolve() {
    local seat="${1:?seat}" want="" source="" var candidate

    var=$(seat_var AGENT "$seat")
    want="${!var:-}"
    [[ -n "$want" ]] && source="$var"

    if [[ -z "$want" && -n "${BRAID_AGENT:-}" ]]; then
        want="$BRAID_AGENT"
        source="BRAID_AGENT"
    fi

    if [[ -n "$want" ]]; then
        # A preference outside the repository's list never silently falls back to
        # something else. Adding an agent is a decision, not a discovery: an agent
        # without hooks takes its contract from the prompt and its status from
        # finish.sh, and somebody has to confirm that is enough *here*.
        agent_supported "$want" || die "$(
            printf '%s\n' \
                "'$want' (from $source) is not supported by this repository." \
                "  supported here: $BRAID_AGENTS" \
                "" \
                "  braid config set BRAID_AGENTS '$BRAID_AGENTS $want'" \
                "      decide it here, and commit the decision" \
                "  braid <cmd> --agent <supported>" \
                "      just this once"
        )"
        agent_usable "$want" ||
            die "'$want' (from $source) is not installed on this machine"
        printf '%s %s' "$want" "$source"
        return 0
    fi

    for candidate in $BRAID_AGENTS; do
        agent_usable "$candidate" || continue
        printf '%s %s' "$candidate" "BRAID_AGENTS"
        return 0
    done

    die "$(
        printf '%s\n' \
            "no usable agent for the $seat seat." \
            "  supported here: $BRAID_AGENTS" \
            "  installed:      $(agents_installed || echo none)" \
            "" \
            "  install one, or set BRAID_AGENTS in braid.sh"
    )"
}

agents_installed() {
    local name found=""
    for name in "$BRAID_HOME"/lib/agents/*.sh; do
        name=$(basename "$name" .sh)
        agent_usable "$name" && found="$found $name"
    done
    [[ -n "$found" ]] && printf '%s' "${found# }"
}

# Every adapter braid ships, whether or not this machine can run it. The other half of
# the pair above: `agents_installed` answers "what could this machine run today",
# this one answers "what could this repository choose" — which is the question a team
# is actually deciding, and the reason a name that is not on this list is a typo
# rather than a preference.
agents_shipped() {
    local name found=""
    for name in "$BRAID_HOME"/lib/agents/*.sh; do
        found="$found $(basename "$name" .sh)"
    done
    printf '%s' "${found# }"
}

# Where an adapter lives. One place rather than eight, matching launcher_file, which
# answers the same question about the same kind of file. Non-zero when there is no such
# adapter, so a caller tests the status rather than repeating the path to test it.
#
# launcher_file resolves an override from ~/.config/braid/ first; adapters do not yet,
# and this is the one function that has to learn it when they do.
agent_file() {
    local name="${1:?name}" file
    file="$BRAID_HOME/lib/agents/$name.sh"
    [[ -f "$file" ]] || return 1
    printf '%s' "$file"
}

# Source the adapter for a seat. After this the agent_* functions below are the
# adapter's, and BRAID_RUN_AGENT says which one answered.
agent_load() {
    local seat="${1:?seat}" resolved
    # agent_resolve dies inside a command substitution, which only kills the subshell —
    # so its status has to be propagated or the caller sources lib/agents/.sh and
    # reports a missing file instead of the reason it actually failed.
    resolved=$(agent_resolve "$seat") || exit 1
    BRAID_RUN_AGENT="${resolved%% *}"
    BRAID_RUN_AGENT_REASON="${resolved#* }"
    # shellcheck disable=SC1090
    source "$(agent_file "$BRAID_RUN_AGENT")"
    export BRAID_RUN_AGENT BRAID_RUN_AGENT_REASON
}

# --- models -------------------------------------------------------------------

# The tier for a seat: an explicit BRAID_MODEL_<SEAT>, else whatever the adapter
# recommends. An adapter that recommends nothing lets its CLI choose, which is the
# right answer for a vendor whose model names change faster than this repository can.
agent_model() {
    local seat="${1:?seat}" var
    var=$(seat_var MODEL "$seat")
    if [[ -n "${!var:-}" ]]; then
        printf '%s' "${!var}"
    else
        agent_seat_model "$seat"
    fi
}

# The model for a worker, from the slice's complexity rather than from a model name.
# A slice is the most agent-agnostic artifact braid has — it lives in an issue, written
# by a skill that does not know which agent will run it — so it says how much judgement
# the work needs and the adapter says what that is here.
#
#   BRAID_MODEL_<COMPLEXITY>   this repository, or this session
#   the adapter's mapping      where it is confident enough to have one
#   BRAID_MODEL_WORK           what a worker runs when nothing above said anything.
#                              This is the only place that variable can mean what it is
#                              documented to mean: every worker declares a complexity,
#                              so no path to the work seat avoids this function.
#   nothing                    the CLI chooses, which is right for a vendor whose
#                              model names change faster than braid can track
agent_complexity() {
    local level="${1:-standard}" var model
    case "$level" in
        low | standard | high) ;;
        *) die "unknown complexity '$level' (expected: low, standard, high)" ;;
    esac
    var=$(seat_var MODEL "$level")
    if [[ -n "${!var:-}" ]]; then
        printf '%s' "${!var}"
        return 0
    fi
    model=$(agent_complexity_model "$level")
    [[ -n "$model" ]] || model=$(agent_model work)
    printf '%s' "$model"
}

# How hard a seat is allowed to reason, independently of which model runs it. Resolved
# the way a model is, because the two are presented as a matched pair and were not:
#
#   BRAID_EFFORT_<SEAT>    this repository, or this session
#   the adapter's default  where it has one. Optional, and no adapter ships a value:
#                          effort costs money, and upgrading the engine must not change
#                          what a repository already spends
#   nothing                the CLI keeps whatever the person configured, which is what
#                          makes all of this invisible to a braid.sh that predates it
agent_effort() {
    local seat="${1:?seat}" var
    var=$(seat_var EFFORT "$seat")
    if [[ -n "${!var:-}" ]]; then
        printf '%s' "${!var}"
    elif declare -F agent_seat_effort >/dev/null; then
        agent_seat_effort "$seat"
    fi
}

# A worker gets effort from the same complexity tier that selects its model. Keeping the
# slice agent-agnostic means it still declares one judgement level, rather than learning
# a second vendor-shaped field — and the chain below it is the model's chain exactly,
# down to BRAID_EFFORT_WORK being where a level that says nothing lands.
agent_complexity_effort() {
    local level="${1:-standard}" var effort
    case "$level" in
        low | standard | high) ;;
        *) die "unknown complexity '$level' (expected: low, standard, high)" ;;
    esac
    var=$(seat_var EFFORT "$level")
    if [[ -n "${!var:-}" ]]; then
        printf '%s' "${!var}"
        return 0
    fi
    if declare -F agent_level_effort >/dev/null; then
        effort=$(agent_level_effort "$level")
    fi
    [[ -n "${effort:-}" ]] || effort=$(agent_effort work)
    printf '%s' "$effort"
}

# The portable intersection supported by the bundled Codex and Claude Code adapters.
# An adapter opts into this contract by defining agent_effort_mode; otherwise a value
# must be refused rather than accepted, recorded and silently dropped at launch. A
# project launch hook is itself the explicit escape hatch and receives effort as $4.
# Provider-only levels (`minimal` in Codex, `max` and `ultracode` in Claude Code) remain
# available through each adapter's raw configuration escape hatch.
agent_check_effort() {
    local effort="${1:-}"
    [[ -z "$effort" ]] && return 0
    case "$effort" in
        low | medium | high | xhigh) ;;
        *) die "unknown effort '$effort' (expected: low, medium, high, xhigh)" ;;
    esac
    if ! declare -F agent_effort_mode >/dev/null &&
        ! declare -F braid_agent_command >/dev/null; then
        die "${BRAID_RUN_AGENT:-agent} does not support reasoning effort"
    fi
}

# Checked only where the adapter says what it accepts. A typo in a model name is
# otherwise discovered by the agent, in a panel, several minutes later.
#
# Compared name by name, never by a pattern. Model names are full of hyphens and dots
# and neither is a word character, so matching one is both too loose — a prefix passes —
# and a regex, reading the dots in whatever it was handed as "any character".
agent_check_model() {
    local model="${1:-}" valid candidate
    [[ -n "$model" ]] || return 0
    valid=$(agent_models)
    [[ -n "$valid" ]] || return 0
    for candidate in $valid; do
        [[ "$candidate" == "$model" ]] && return 0
    done
    die "unknown model '$model' for $BRAID_RUN_AGENT (accepts: $valid)"
}

# One of braid's skills as a person types it into the given seat: `/braid-plan` for one
# agent, `$braid-plan` for another, and plainly named for one that loads none. Printed to
# the person, so a seat that cannot resolve still gets the name rather than an error.
seat_skill() {
    local seat="${1:?seat}" name="${2:?skill}" spelled
    spelled=$(
        agent_load "$seat" >/dev/null 2>&1 || exit 1
        declare -F agent_loads_skills >/dev/null && agent_loads_skills || exit 1
        printf '%s%s' "$(agent_skill_prefix)" "$name"
    ) || spelled="the $name skill"
    printf '%s' "$spelled"
}

# How to put one of braid's own skills in front of an agent. An agent that loads skills
# is told the name; one that does not is handed the markdown, which is all a skill is.
# Same shape as the contract: braid delivers the thing, not the mechanism.
agent_skill_prompt() {
    local name="${1:?skill}" file="$BRAID_HOME/lib/skills/$1/SKILL.md"
    if declare -F agent_loads_skills >/dev/null && agent_loads_skills; then
        printf '%s%s' "$(agent_skill_prefix)" "$name"
    elif [[ -f "$file" ]]; then
        # The frontmatter is addressed to a skill loader, not to a reader. awk rather
        # than sed: the compact sed form for this is a GNU extension, and macOS ships BSD.
        awk 'NR == 1 && $0 == "---" { inside = 1; next }
             inside && $0 == "---" { inside = 0; next }
             !inside' "$file"
    else
        die "no skill '$name' in $BRAID_HOME/lib/skills/"
    fi
}

# --- adapter defaults ---------------------------------------------------------

# Overridable from braid.sh, the same escape hatch every other seam has: a project can
# replace the launch command wholesale without editing an adapter that braid upgrade
# will replace.
#
# Both run in the C locale, for the reason shell_quote gives. Set here rather than asked
# of each adapter, because the command line is built by whoever wrote the adapter or the
# project's hook, with `printf %q` — and the prompt it quotes is the one argument certain
# to carry an em dash.
agent_cmd() {
    local LC_ALL=C
    if declare -F braid_agent_command >/dev/null; then
        braid_agent_command "$@"
    else
        agent_command "$@"
    fi
}

# For a launcher with no terminal. An interactive TUI started without a tty either
# refuses or hangs, and a hung worker with no output is the worst state to debug.
#
# The project's hook outranks the adapter here exactly as it does above. "Replace the
# launch command wholesale" has to mean both commands or it means the seat you sit in
# front of and not the workers you do not — and detached is the path most launches take.
#
# A project whose replacement is itself a TUI needs the second hook, because braid cannot
# tell one command line from another. `braid doctor` says which of the two it found.
agent_cmd_headless() {
    local LC_ALL=C
    if declare -F braid_agent_command_headless >/dev/null; then
        braid_agent_command_headless "$@"
    elif declare -F braid_agent_command >/dev/null; then
        braid_agent_command "$@"
    elif declare -F agent_command_headless >/dev/null; then
        agent_command_headless "$@"
    else
        agent_command "$@"
    fi
}
