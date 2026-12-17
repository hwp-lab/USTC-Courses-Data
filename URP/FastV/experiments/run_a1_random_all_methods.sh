#!/usr/bin/env bash
project_root="$(cd "$(dirname "$0")/../.." && pwd)"
set -Eeuo pipefail
repo="$(cd -- "$(dirname -- "$0")/.." && pwd)"
gpu="${1:-0}"
if (( $# )); then shift; fi
exec python3 "$repo/experiments/a1_suite.py" --all-methods --gpu "$gpu" "$@"
