#!/usr/bin/env bash
set -euo pipefail

SWAP_GB="${1:-0}"

bash scripts/ci_cleanup.sh "$SWAP_GB"

sudo apt-get update
sudo apt-get install -y --no-install-recommends \
  zstd xz-utils patch pkg-config python3-setuptools elfutils time

python3 scripts/fetch_source.py --source-mode prepared --pgo --deps
python3 scripts/apply_patches.py

# Freeze source timestamps outside out/ so restored ninja builds stay valid across runners.
find build/src -path build/src/out -prune -o -exec touch -h -d '2020-01-01T00:00:00Z' {} +
