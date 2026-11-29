#!/usr/bin/env bash
# Launch a wave, never more than the machine can take at once.
#
#   braid wave 2                 the slices in wave 2 of plan.md, once their blockers are in
#   braid wave 01-schema 03-ui   these slices, whatever the plan says
#
# A slice already launched or already in the branch is skipped, so the same command run
# again launches only what is left. It exits 1 when any slice failed to launch.
#
#     --capacity N     workers at once  (default: BRAID_MAX_WORKERS)
#     --timeout N      how long to hold the queue open   (default: 900)
#     --dry-run        say what would launch, launch nothing
#
# The queue lives here rather than in the orchestrator's head. "Remember to only launch
# four" is exactly the instruction a model drops on the seventh iteration, and the cost
# of dropping it is a machine that stops responding in the middle of a wave.
#
# It returns once everything is **launched**, not once everything is done — `braid wait`
# is the waiting primitive, and keeping them separate means the wave command does not
# have to guess how long work takes.

set -uo pipefail

# shellcheck source=worker.sh
source "$BRAID_HOME/lib/worker.sh"
# shellcheck source=source.sh
source "$BRAID_HOME/lib/source.sh"

CAPACITY=""
TIMEOUT=900
DRY=0
ARGS=()

while [[ $# -gt 0 ]]; do
    case "$1" in
        --capacity)
            CAPACITY=$(flag_value --capacity "${2-}") || exit 1
            shift 2
            ;;
        --timeout)
            TIMEOUT=$(flag_value --timeout "${2-}") || exit 1
            shift 2
            ;;
        --dry-run)
            DRY=1
            shift
            ;;
        --)
            shift
            break
            ;;
        -h | --help)
            braid_help "$0"
            exit 0
            ;;
        -*) die "unknown argument: $1" ;;
        *)
            ARGS+=("$1")
            shift
            ;;
    esac
done

braid_config
refuse_worker_seat

[[ "${#ARGS[@]}" -gt 0 ]] || die "usage: braid wave <number> | braid wave <slice> [slice…]"

FEATURE=$(branch_slug "$(current_branch)")
DIR=$(slice_dir "$FEATURE")

# A single bare number is a wave in the plan when the plan has one by that number, and a
# slice otherwise: `02` is a slice id in files mode and `1531` an issue with a tracker,
# and both were refused as waves the plan did not have.
SLICES=()
WAVE=""
if [[ "${#ARGS[@]}" -eq 1 && "${ARGS[0]}" =~ ^[0-9]+$ ]] &&
    PLAN_BODY=$(fetch_plan "$FEATURE" 2>/dev/null) &&
    line=$(slice_field "$PLAN_BODY" "wave ${ARGS[0]}"); then
    WAVE="${ARGS[0]}"
    IFS=', ' read -r -a SLICES <<<"$line"
    note "wave $WAVE: ${SLICES[*]}"
else
    SLICES=("${ARGS[@]}")
fi

# Resolved before anything launches — every one of them fetched, not merely named. Half
# a wave in flight and then "no such slice" is the worst moment to find out a name was
# wrong, and with a tracker it is also the worst moment to find out the network is down.
export BRAID_RUN_FEATURE="$FEATURE"
PATHS=()
for slice in "${SLICES[@]}"; do
    [[ -n "$slice" ]] || continue
    if [[ -f "$slice" ]]; then
        PATHS+=("$slice")
    elif [[ -f "$DIR/$slice.md" ]]; then
        PATHS+=("$DIR/$slice.md")
    # In a subshell: fetch_slice dies on a missing slice, and silenced, it took wave with it.
    elif (fetch_slice "$slice") >/dev/null 2>&1; then
        PATHS+=("$slice")
    elif [[ "${#ARGS[@]}" -eq 1 && "$slice" =~ ^[0-9]+$ ]]; then
        die "$(printf '%s\n' \
            "no wave $slice in this feature's plan, and no slice '$slice' (source: $BRAID_SLICE_SOURCE). the plan has:" \
            "$( (slice_block "$(fetch_plan "$FEATURE" 2>/dev/null)" 2>/dev/null || echo '(no plan — run: braid plan)') | sed 's/^/  /')")"
    else
        die "no slice '$slice' (source: $BRAID_SLICE_SOURCE)"
    fi
done
[[ "${#PATHS[@]}" -gt 0 ]] || die "nothing to launch"

slice_id_of() { if [[ -f "$1" ]]; then basename "$1" .md; else printf '%s' "$1"; fi; }

# A wave from the plan waits for what it is built on. Named slices are the override: they
# launch whatever the plan says, which is what naming them is for.
if [[ -n "$WAVE" ]]; then
    MISSING=""
    for path in "${PATHS[@]}"; do
        if [[ -f "$path" ]]; then body=$(cat "$path"); else body=$(fetch_slice "$path"); fi
        for blocker in $(slice_blocked_by "$body"); do
            slice_landed "$blocker" "$(current_branch)" ||
                MISSING="$MISSING
  $(slice_id_of "$path") needs $blocker"
        done
    done
    [[ -z "$MISSING" ]] ||
        die "$(printf '%s\n' \
            "wave $WAVE is built on slices that are not in $(current_branch) yet:${MISSING}" \
            "integrate them first (braid next says where they are), or name the slices to launch anyway.")"
fi

# Run again after a timeout, or after a wave half went in, the same command launches only
# what is still to launch. A slice already in the branch was relaunched from scratch.
TODO=()
for path in "${PATHS[@]}"; do
    id=$(slice_id_of "$path")
    if slice_landed "$id" "$(current_branch)"; then
        info "$id: already in $(current_branch), skipped"
    elif git -C "$(primary_checkout)" show-ref --verify --quiet "refs/heads/$(branch_for_id "$id")"; then
        info "$id: already launched, skipped — braid status says where it is"
    else
        TODO+=("$path")
    fi
done
[[ "${#TODO[@]}" -gt 0 ]] || {
    note "nothing to launch: every slice is already launched or in $(current_branch)"
    exit 0
}
PATHS=("${TODO[@]}")

CAPACITY="${CAPACITY:-$BRAID_MAX_WORKERS}"
export BRAID_RUN_CAPACITY="$CAPACITY"

if [[ "$DRY" -eq 1 ]]; then
    note "would launch ${#PATHS[@]} workers, $CAPACITY at a time:"
    for path in "${PATHS[@]}"; do printf '  %s\n' "$path" >&2; done
    exit 0
fi

note "${#PATHS[@]} slices, $CAPACITY at a time"
STARTED=$(date +%s)
LAUNCHED=0
INDEX=0

while [[ "$INDEX" -lt "${#PATHS[@]}" ]]; do
    running=$(workers_running)
    while [[ "$running" -lt "$CAPACITY" && "$INDEX" -lt "${#PATHS[@]}" ]]; do
        path="${PATHS[$INDEX]}"
        INDEX=$((INDEX + 1))
        if bash "$BRAID_HOME/lib/spawn.sh" "$path"; then
            LAUNCHED=$((LAUNCHED + 1))
            running=$((running + 1))
        else
            # One slice failing to launch does not cancel the wave. It is reported here
            # and it is absent from status, which is where the orchestrator will look.
            warn "could not launch $path — continuing with the rest of the wave"
        fi
    done

    [[ "$INDEX" -lt "${#PATHS[@]}" ]] || break

    elapsed=$(($(date +%s) - STARTED))
    if [[ "$elapsed" -ge "$TIMEOUT" ]]; then
        warn "$((${#PATHS[@]} - INDEX)) slices still queued after ${elapsed}s — run the same command again"
        exit 3
    fi
    progress "queue: $((${#PATHS[@]} - INDEX)) waiting for a slot… ${elapsed}s"
    sleep 10
done
progress_done

note "launched $LAUNCHED of ${#PATHS[@]}"
note "watch it with: braid status — then: braid wait"
# Not a success when a slice did not launch: the wave the orchestrator asked for is not the
# wave that is running, and an exit 0 let it go on to wait for slices that never started.
[[ "$LAUNCHED" -eq "${#PATHS[@]}" ]] || exit 1
