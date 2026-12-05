#!/usr/bin/env bash
# Runs the 1.0 rewrite with braid 0.4.3; replaced by .braid/ when the rewrite lands.

: "${BRAID_AGENTS:=claude}"
: "${BRAID_SLICE_SOURCE:=files}"
: "${BRAID_FEATURES_DIR:=roadmap}"

braid_provision() { :; }

# test.sh gives the suites a temporary HOME of their own.
braid_verify() {
    (cd "$1" && ./check.sh)
}

braid_teardown() { :; }
braid_teardown_feature() { :; }
