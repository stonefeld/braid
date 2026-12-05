#!/usr/bin/env bash
# ./test.sh runs every test; ./test.sh cli rules runs test/test_cli.py and test/test_rules.py.
# The whole run gets a HOME, XDG_* and TMPDIR of its own, and test/__init__.py refuses to start without them.
set -eu
cd "$(dirname "$0")"

run=$(mktemp -d)
trap 'rm -rf "$run"' EXIT
mkdir "$run/home" "$run/config" "$run/data" "$run/cache" "$run/state" "$run/tmp"
export BRAID_TEST_RUN="$run" HOME="$run/home" TMPDIR="$run/tmp"
export XDG_CONFIG_HOME="$run/config" XDG_DATA_HOME="$run/data" XDG_CACHE_HOME="$run/cache" XDG_STATE_HOME="$run/state"

if [ $# -eq 0 ]; then
    set -- discover -s test -t .
else
    for name in "$@"; do set -- "$@" "test.test_$name" && shift; done
fi
python3 -m unittest "$@"
