#!/usr/bin/env bash
project_root="$(cd "$(dirname "$0")/../.." && pwd)"
set -Eeuo pipefail

urp="$(cd -- "$(dirname -- "$0")/../.." && pwd)"
gpu="${1:-0}"
mode="${2:-}"
if [[ ! "$gpu" =~ ^[0-9]+$ || "$#" -gt 2 || ( -n "$mode" && "$mode" != --three-seeds && "$mode" != --dry-run ) ]]; then
    printf 'Usage: %s [GPU_INDEX] [--three-seeds|--dry-run]\n' "$0" >&2
    exit 2
fi

methods=(VisPruner FastV FasterVLM)
seeds=(1)
if [[ "$mode" == --three-seeds ]]; then
    seeds=(1 2 3)
fi

if [[ "$mode" != --dry-run ]]; then
    gpu_uuid="$(nvidia-smi -i "$gpu" --query-gpu=uuid --format=csv,noheader)"
    if [[ "$gpu_uuid" != GPU-* || -n "$(nvidia-smi -i "$gpu_uuid" --query-compute-apps=pid --format=csv,noheader)" ]]; then
        printf 'GPU %s is unavailable or already in use.\n' "$gpu" >&2
        exit 1
    fi
    export CUDA_VISIBLE_DEVICES="$gpu_uuid"
    export OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2
    batch="pope_a4_llava7b_keep58_fp16_$(TZ=Asia/Shanghai date +%Y%m%d_%H%M%S)_${BASHPID}"
    for method in "${methods[@]}"; do
        mkdir "$urp/$method/experiments/results/$batch"
    done
    master="$urp/VisPruner/experiments/results/$batch"
    printf 'GPU %s (%s)\nLog: %s/run.log\n' "$gpu" "$gpu_uuid" "$master"
    exec >> "$master/run.log" 2>&1
    trap 'status=$?; printf "EXIT %s %s\\n" "$status" "$(date -Is)"; printf "%s\\n" "$status" > "$master/exit_code"' EXIT
    nvidia-smi -i "$gpu_uuid" > "$master/gpu_before.txt"
    for method in "${methods[@]}"; do
        git -C "$urp/$method" rev-parse HEAD > "$urp/$method/experiments/results/$batch/git_revision.txt"
    done
fi

run_group() {
    local method="$1" group="$2" strategy="$3" ratio="$4"
    local seed result round
    shift 4
    local rounds=("$@")
    if (( ${#rounds[@]} == 0 )); then
        rounds=(deterministic)
    fi
    for seed in "${rounds[@]}"; do
        local options=(--model-size 7b --keep-tokens 58 --layer 2 --strategy "$strategy" --important-ratio "$ratio")
        round=round1
        if [[ "$seed" != deterministic ]]; then
            round="seed$seed"
            options+=(--seed "$seed")
        fi
        if [[ "$mode" == --dry-run ]]; then
            printf '%s %s %s:' "$method" "$group" "$round"
            printf ' %q' "${options[@]}"
            printf '\n'
            continue
        fi
        result="$urp/$method/experiments/results/$batch/$group/$round"
        mkdir -p "$(dirname -- "$result")"
        printf '%s START %s %s %s\n' "$(date -Is)" "$method" "$group" "$round"
        bash "$urp/$method/experiments/run_pope.sh" "${options[@]}" --output-dir "$result" > "$result.log" 2>&1
        test -s "$result/summary.json"
        printf '%s DONE %s\n' "$(date -Is)" "$result"
    done
}

run_group VisPruner all_random random 0.0 "${seeds[@]}"
run_group VisPruner all_important original 1.0
run_group VisPruner important_random important_random 0.5 "${seeds[@]}"
run_group VisPruner important_diversity original 0.5
run_group FastV all_random random 0.0 "${seeds[@]}"
run_group FasterVLM all_random random 0.0 "${seeds[@]}"

if [[ "$mode" == --dry-run ]]; then
    exit 0
fi

python3 - "$urp" "$batch" "${seeds[@]}" <<'PYTHON'
import csv
import json
from pathlib import Path
from statistics import mean
import sys

root = Path(sys.argv[1])
batch = sys.argv[2]
seeds = [int(seed) for seed in sys.argv[3:]]
groups = [
    ("VisPruner", "all_random", "random", 0.0, seeds),
    ("VisPruner", "all_important", "original", 1.0, [None]),
    ("VisPruner", "important_random", "important_random", 0.5, seeds),
    ("VisPruner", "important_diversity", "original", 0.5, [None]),
    ("FastV", "all_random", "random", 0.0, seeds),
    ("FasterVLM", "all_random", "random", 0.0, seeds),
]
splits = ("random", "popular", "adversarial")
runs, comparisons = [], []
manifest = None
for method, group, strategy, ratio, group_seeds in groups:
    directory = root / method / "experiments/results" / batch / group
    round_rows = []
    for seed in group_seeds:
        name = "round1" if seed is None else f"seed{seed}"
        path = directory / name / "summary.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        case = data["case"]
        if (data["samples"], data["kept_visual_tokens"], data["model_size"]) != (8910, 58, "7b"):
            raise RuntimeError(f"Unexpected sample, token or model settings in {path}")
        if (case["strategy"], case["important_ratio"], case["seed"]) != (strategy, ratio, seed):
            raise RuntimeError(f"Unexpected strategy settings in {path}")
        if manifest is None:
            manifest = data["manifest_sha256"]
        if data["manifest_sha256"] != manifest:
            raise RuntimeError(f"Mismatched question manifest in {path}")
        quality = data["quality"]
        metrics = {
            **{f"{split}_f1": quality["splits"][split]["f1_x100"] for split in splits},
            "mean_f1": quality["mean_f1_x100"],
            "mean_seconds": data["mean_seconds"], "median_seconds": data["median_seconds"],
            "peak_allocated_mib": data["max_peak_allocated_mib"],
        }
        round_rows.append(metrics)
        runs.append({
            "method": method, "group": group, "round": name,
            "keep_tokens": 58, "samples": data["samples"], **metrics, "result": str(path),
        })
    comparisons.append({
        "method": method, "group": group, "rounds": len(round_rows), "keep_tokens": 58,
        **{key: mean(row[key] for row in round_rows) for key in round_rows[0]},
    })

output = root / "VisPruner/experiments/results" / batch
complete = next(row for row in comparisons if row["group"] == "important_diversity")
deltas = []
for control in comparisons:
    if control is complete:
        continue
    keys = [f"{split}_f1" for split in splits] + ["mean_f1"]
    deltas.append({
        "control_method": control["method"], "control_group": control["group"],
        **{f"delta_{key}": complete[key] - control[key] for key in keys},
    })
for name, rows in (("rounds.tsv", runs), ("comparison.tsv", comparisons), ("diversity_deltas.tsv", deltas)):
    with (output / name).open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), delimiter="\t")
        writer.writeheader()
        writer.writerows(rows)
PYTHON
printf 'Summary: %s/comparison.tsv\n' "$master"
