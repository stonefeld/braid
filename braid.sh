#!/usr/bin/env bash
# Runs the 1.0 rewrite with braid 0.4.3; replaced by .braid/ when the rewrite lands.

: "${BRAID_AGENTS:=claude}"
: "${BRAID_SLICE_SOURCE:=files}"
: "${BRAID_FEATURES_DIR:=roadmap}"

braid_provision() { :; }

# A temporary HOME, so no suite can touch the real one's skills.
braid_verify() {
    (cd "$1" && HOME="$(mktemp -d)" ./test.sh)
}

braid_teardown() { :; }
braid_teardown_feature() { :; }
