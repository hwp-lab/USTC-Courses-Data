#!/usr/bin/env bash
project_root="$(cd "$(dirname "$0")/../.." && pwd)"
set -Eeuo pipefail

urp="$(cd -- "$(dirname -- "$0")/../.." && pwd)"
gpu="${1:-0}"
mode="${2:-}"
if [[ ! "$gpu" =~ ^[0-9]+$ || "$#" -gt 2 || ( -n "$mode" && "$mode" != --dry-run ) ]]; then
    printf 'Usage: %s [GPU_INDEX] [--dry-run]\n' "$0" >&2
    exit 2
fi

methods=(FastV FasterVLM VisPruner)
datasets=(aokvqa nocaps pope)
model="$urp/models/llava-v1.5-13b"
if [[ "$mode" == --dry-run ]]; then
    batch=dry_run
else
    batch="llava13b_keep29_fp16_$(TZ=Asia/Shanghai date +%Y%m%d_%H%M%S)_${BASHPID}"
fi

select_command() {
    case "$dataset:$method" in
        aokvqa:FastV)
            command=(.conda/bin/python -u experiments/aokvqa_full_timing.py
                --model-path "$model" --use-fast-v --fast-v-inplace
                --fast-v-sys-length 35 --fast-v-image-token-length 576 --fast-v-attention-rank 29
                --fast-v-agg-layer 2 --output-path "$result/fastv.json")
            ;;
        aokvqa:FasterVLM)
            command=(.conda/bin/python -u experiments/m2_aokvqa.py
                --visual-token-num 29 --limit 1145 --output-dir "$result")
            ;;
        aokvqa:VisPruner)
            command=(.conda/bin/python -u experiments/m2_vispruner_aokvqa.py
                --model-path "$model" --visual-token-num 29 --important-ratio 0.5
                --limit 1145 --output-dir "$result")
            ;;
        nocaps:FastV)
            command=(.conda/bin/python -u experiments/nocaps_a1_inplace_timing.py
                --model-path "$model" --mode fastv --keep-tokens 29 --max-new-tokens 64
                --output-path "$result/fastv.json")
            ;;
        nocaps:FasterVLM)
            command=(.conda/bin/python -u experiments/m3_nocaps.py
                --model-size 13b --visual-token-num 29 --test-size 1000 --output-dir "$result")
            ;;
        nocaps:VisPruner)
            command=(.conda/bin/python -u experiments/m3_vispruner_nocaps.py
                --model-path "$model" --visual-token-num 29 --important-ratio 0.5
                --output-path "$result/vispruner.json")
            ;;
        pope:*)
            command=(bash experiments/run_pope.sh --model-size 13b --keep-tokens 29
                --layer 2 --important-ratio 0.5 --strategy original --output-dir "$result")
            ;;
    esac
}

if [[ -z "$mode" ]]; then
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

    test -d "$model"
    for method in "${methods[@]}"; do
        test -x "$urp/$method/.conda/bin/python"
        mkdir "$urp/$method/experiments/results/$batch"
    done
    master="$urp/FastV/experiments/results/$batch"
    printf 'GPU %s (%s)\nLog: %s/run.log\n' "$gpu" "$gpu_uuid" "$master"
    exec >> "$master/run.log" 2>&1
    trap 'status=$?; printf "EXIT %s %s\\n" "$status" "$(date -Is)"; printf "%s\\n" "$status" > "$master/exit_code"' EXIT
    nvidia-smi -i "$gpu_uuid" > "$master/gpu_before.txt"
    for method in "${methods[@]}"; do
        git -C "$urp/$method" rev-parse HEAD > "$urp/$method/experiments/results/$batch/git_revision.txt"
    done
fi

for dataset in "${datasets[@]}"; do
    for method in "${methods[@]}"; do
        repo="$urp/$method"
        result="$repo/experiments/results/$batch/$dataset"
        select_command
        if [[ "$mode" == --dry-run ]]; then
            printf '%s %s:' "$dataset" "$method"
            printf ' %q' "${command[@]}"
            printf '\n'
            continue
        fi
        # Only evaluators that take a file path need their directory created here.
        if [[ "$dataset" != pope && "$method" == FastV || "$dataset:$method" == nocaps:VisPruner ]]; then
            mkdir "$result"
        fi
        printf '%s START %s %s\n' "$(date -Is)" "$dataset" "$method"
        (
            cd "$repo"
            export PYTHONPATH="$repo:$repo/src/LLaVA:$repo/src/transformers/src"
            "${command[@]}"
        ) > "$result.log" 2>&1
        printf '%s DONE %s\n' "$(date -Is)" "$result"
    done
done
if [[ "$mode" == --dry-run ]]; then
    exit 0
fi

python3 - "$urp" "$batch" "$master/comparison.tsv" <<'PYTHON'
import csv
import json
from pathlib import Path
import sys

root, batch, target = sys.argv[1:]
records = []
expected = {"aokvqa": 1145, "nocaps": 1000, "pope": 8910}


def read(path):
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


for dataset, expected_count in expected.items():
    for method in ("FastV", "FasterVLM", "VisPruner"):
        directory = Path(root) / method / "experiments/results" / batch / dataset
        if method == "FastV" and dataset in ("aokvqa", "nocaps"):
            path = directory / "fastv.json"
        elif method == "VisPruner" and dataset == "nocaps":
            path = directory / "vispruner.json"
        else:
            path = directory / "summary.json"
        result = read(path)
        timing = result if path.name == "summary.json" else read(path.with_name(path.name + ".timing.json"))
        if dataset == "aokvqa":
            samples = len(result["output"]) if method == "FastV" else result["samples"]
            score = 100 * float(result.get("acc", result.get("accuracy")))
            metric = "Accuracy (%)"
        elif dataset == "nocaps":
            samples, score = result["sample_count"], result["cider_x100"]
            metric = "CIDEr x100"
        else:
            samples, score = result["samples"], result["quality"]["mean_f1_x100"]
            metric = "Mean POPE F1 x100"
        if samples != expected_count or score is None:
            raise RuntimeError(f"Incomplete evaluation: {path}")
        counts = result.get("reported_visual_tokens")
        if counts is None:
            selected = result.get("kept_visual_tokens")
            if selected is None and dataset == "nocaps":
                selected = result.get("fastv", result.get("vispruner", {}))["keep_tokens"]
            if selected is not None:
                counts = [selected]
        if counts is not None and {str(count) for count in counts} != {"29"}:
            raise RuntimeError(f"Unexpected token count: {path}")
        records.append({
            "dataset": dataset, "model": "LLaVA-1.5-13B", "method": method,
            "keep_tokens": 29, "samples": samples, "metric": metric, "score": score,
            "mean_seconds": timing.get("mean_seconds", timing.get("mean_generate_seconds")),
            "median_seconds": timing.get("median_seconds", timing.get("median_generate_seconds")),
            "peak_allocated_mib": timing["max_peak_allocated_mib"], "result": str(path),
        })

with open(target, "x", encoding="utf-8", newline="") as stream:
    writer = csv.DictWriter(stream, fieldnames=list(records[0]), delimiter="\t")
    writer.writeheader()
    writer.writerows(records)
PYTHON
printf 'Summary: %s/comparison.tsv\n' "$master"
