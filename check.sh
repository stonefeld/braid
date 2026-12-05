#!/bin/sh
# Everything CI checks, in the order it fails fastest; the tools are pinned so local and CI agree.
set -eu
cd "$(dirname "$0")"
uvx ruff@0.17.6 format --check
uvx ruff@0.17.6 check
uvx basedpyright@1.40.2
uvx --from shellcheck-py==0.11.0.1 shellcheck --shell=sh bin/braid check.sh install.sh
uvx --from shellcheck-py==0.11.0.1 shellcheck test.sh
./test.sh
