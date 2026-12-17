#!/usr/bin/env bash
project_root="$(cd "$(dirname "$0")/../.." && pwd)"
set -Eeuo pipefail

urp="$(cd -- "$(dirname -- "$0")/../.." && pwd)"
gpu="${1:-0}"
mode="${2:-}"
if [[ ! "$gpu" =~ ^[0-9]+$ || "$#" -gt 2 || ( "$mode" != "" && "$mode" != --smoke && "$mode" != --dry-run ) ]]; then
    printf 'Usage: %s [GPU_INDEX] [--smoke|--dry-run]\n' "$0" >&2
    exit 2
fi

methods=(FasterVLM VisPruner)
datasets=(aokvqa nocaps pope)
models=(7b 13b)
if [[ "$mode" == --dry-run ]]; then
    for dataset in "${datasets[@]}"; do
        for size in "${models[@]}"; do
            for method in "${methods[@]}"; do
                printf '%s\t%s\t%s\t576\n' "$method" "$dataset" "$size"
            done
        done
    done
    exit 0
fi

gpu_uuid="$(nvidia-smi -i "$gpu" --query-gpu=uuid --format=csv,noheader)"
if [[ "$gpu_uuid" != GPU-* || -n "$(nvidia-smi -i "$gpu_uuid" --query-compute-apps=pid --format=csv,noheader)" ]]; then
    printf 'GPU %s is unavailable or already in use.\n' "$gpu" >&2
    exit 1
fi

export CUDA_VISIBLE_DEVICES="$gpu_uuid"
export HF_HOME="$urp/hf_cache" HF_HUB_OFFLINE=1 HF_DATASETS_OFFLINE=1 TRANSFORMERS_OFFLINE=1
export TMPDIR="$project_root/.runtime/tmp" TMP="$project_root/.runtime/tmp" TEMP="$project_root/.runtime/tmp"
export PIP_CACHE_DIR="$project_root/.runtime/pip_cache"
export PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1
export OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2

smoke=()
batch="unpruned_baselines_fp16"
if [[ "$mode" == --smoke ]]; then
    smoke=(--smoke)
    batch="unpruned_baselines_first5_fp16"
fi
batch+="$(TZ=Asia/Shanghai date +_%Y%m%d_%H%M%S)_${BASHPID}"
for method in "${methods[@]}"; do
    mkdir "$urp/$method/experiments/results/$batch"
done
master="$urp/FasterVLM/experiments/results/$batch"
printf 'GPU %s (%s)\nLog: %s/run.log\n' "$gpu" "$gpu_uuid" "$master"
exec >> "$master/run.log" 2>&1
trap 'status=$?; printf "EXIT %s %s\\n" "$status" "$(date -Is)"; printf "%s\\n" "$status" > "$master/exit_code"' EXIT
nvidia-smi -i "$gpu_uuid" > "$master/gpu_before.txt"
for method in "${methods[@]}"; do
    repo="$urp/$method"
    git -C "$repo" rev-parse HEAD > "$repo/experiments/results/$batch/git_revision.txt"
done
for dataset in "${datasets[@]}"; do
    for size in "${models[@]}"; do
        for method in "${methods[@]}"; do
            repo="$urp/$method"
            result="$repo/experiments/results/$batch/${dataset}_llava${size}_keep576"
            printf '%s START %s %s %s\n' "$(date -Is)" "$method" "$dataset" "$size"
            (
                cd "$repo"
                export PYTHONPATH="$repo"
                .conda/bin/python -u experiments/run_unpruned_baseline.py "$dataset" "$size" "$result" "${smoke[@]}"
            ) > "$result.log" 2>&1
            test -s "$result/baseline_summary.json"
            printf '%s DONE %s\n' "$(date -Is)" "$result"
        done
    done
done

python3 - "$urp" "$batch" "$master/comparison.tsv" <<'PYTHON'
import csv
import json
from pathlib import Path
import sys

root, batch, destination = sys.argv[1:]
records = []
for method in ("FasterVLM", "VisPruner"):
    for path in sorted((Path(root) / method / "experiments/results" / batch).glob("*/baseline_summary.json")):
        records.append(json.loads(path.read_text(encoding="utf-8")))
if len(records) != 12:
    raise RuntimeError(f"Expected 12 baseline runs, got {len(records)}")
records.sort(key=lambda row: (row["dataset"], int(row["model_size"].removesuffix("b")), row["method"]))
with open(destination, "x", encoding="utf-8", newline="") as stream:
    writer = csv.DictWriter(stream, fieldnames=list(records[0]), delimiter="\t")
    writer.writeheader()
    writer.writerows(records)
PYTHON
