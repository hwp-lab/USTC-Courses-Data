#!/usr/bin/env bash
project_root="$(cd "$(dirname "$0")/../.." && pwd)"
set -euo pipefail
cd "$(dirname -- "$(realpath -- "$0")")/.."
: "${CUDA_VISIBLE_DEVICES:?Set CUDA_VISIBLE_DEVICES to one GPU UUID}"
export HF_HOME="$project_root"/hf_cache
export HF_HUB_OFFLINE=1 HF_DATASETS_OFFLINE=1 TRANSFORMERS_OFFLINE=1
export TMPDIR="$project_root/.runtime/tmp" TMP="$project_root/.runtime/tmp" TEMP="$project_root/.runtime/tmp"
export PIP_CACHE_DIR="$project_root/.runtime/pip_cache"
export PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$PWD:$project_root/FastV/src/LLaVA:$project_root/FastV/src/transformers/src"
exec .conda/bin/python -u "experiments/pope_fastv.py" "$@"
