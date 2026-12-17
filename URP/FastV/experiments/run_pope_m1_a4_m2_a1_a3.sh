#!/usr/bin/env bash
project_root="$(cd "$(dirname "$0")/../.." && pwd)"
set -Eeuo pipefail

urp="$project_root"
order=(m1 a4 m2 a1 a2 a3)
repos=(FastV FasterVLM VisPruner)
declare -A model=( [m1]=7b [a4]=7b [m2]=13b [a1]=7b [a2]=7b [a3]=7b )

if [[ ${1:-} == --dry-run ]]; then
    dry_run=1
    stamp=dry_run
    resume=0
else
    dry_run=0
    gpu_index="${1:?Usage: run_pope_m1_a4_m2_a1_a3.sh GPU_INDEX RUN_STAMP SMOKE_STAMP [--resume]}"
    stamp="${2:?Specify run timestamp YYYYMMDD_HHMMSS}"
    smoke_stamp="${3:?Specify timestamp of passing smoke tests}"
    [[ "$gpu_index" =~ ^[0-9]+$ && "$stamp" =~ ^[0-9]{8}_[0-9]{6}$ && "$smoke_stamp" =~ ^[0-9]{8}_[0-9]{6}$ ]]
    resume=0
    if [[ "$#" == 4 && "$4" == --resume ]]; then
        resume=1
    elif [[ "$#" != 3 ]]; then
        printf "Usage: %s GPU_INDEX RUN_STAMP SMOKE_STAMP [--resume]\n" "$0" >&2
        exit 2
    fi
    export CUDA_VISIBLE_DEVICES OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2
    CUDA_VISIBLE_DEVICES="$(nvidia-smi -i "$gpu_index" --query-gpu=uuid --format=csv,noheader)"
    [[ "$CUDA_VISIBLE_DEVICES" == GPU-* ]]
    for repo in "${repos[@]}"; do
        smoke="$urp/$repo/experiments/results/pope_first5_fp16_$smoke_stamp"
        [[ "$(cat "$smoke/exit_code")" == 0 ]]
        test -x "$urp/$repo/experiments/run_pope.sh"
    done
    master="$urp/FastV/experiments/results/pope_m1_a4_m2_a1_a3_fp16_$stamp"
    if ((resume)); then
        test -s "$master/run.log"
        test -s "$master/source_sha256.txt"
        if [[ -f "$master/exit_code" ]]; then
            mv -- "$master/exit_code" "$master/exit_code_before_resume_$(date +%s)"
        fi
    else
        mkdir "$master"
    fi
    exec >> "$master/run.log" 2>&1
    trap 'code=$?; echo "EXIT $code $(date -Is)"; printf "%s\n" "$code" > "$master/exit_code"' EXIT
    if ((resume)); then
        printf "RESUME %s GPU %s (%s); M1/M2 use round1\n" "$(date -Is)" "$gpu_index" "$CUDA_VISIBLE_DEVICES"
        sha256sum "$0" "$urp/FastV/experiments/pope_report.py" >> "$master/source_sha256_resume.txt"
    else
        printf "START %s GPU %s (%s)\n" "$(date -Is)" "$gpu_index" "$CUDA_VISIBLE_DEVICES"
        nvidia-smi -i "$CUDA_VISIBLE_DEVICES" > "$master/gpu_before.txt"
        sha256sum "$urp/datasets/pope/llava_pope_test.jsonl" "$urp"/datasets/pope/coco/*.json > "$master/dataset_sha256.txt"
        for repo in "${repos[@]}"; do
            root="$urp/$repo"
            git -C "$root" rev-parse HEAD > "$master/git_$repo.txt"
            sha256sum "$root"/experiments/pope_*.py "$root/experiments/run_pope.sh" >> "$master/source_sha256.txt"
        done
        sha256sum "$0" "$urp/FastV/experiments/a3_random_selector.py" >> "$master/source_sha256.txt"
    fi
fi

result_dir() {
    printf "%s/%s/experiments/results/pope_%s_llava%s_fp16_%s" "$urp" "$1" "$phase" "${model[$phase]}" "$stamp"
}

run() {
    local repo="$1" name="$2" count="$3"
    shift 3
    if ((dry_run)); then
        printf "%s\t%s\t%s\t%s\t%s\n" "$phase" "$repo" "${model[$phase]}" "$name" "$count $*"
        return
    fi
    local phase_dir output busy
    phase_dir="$(result_dir "$repo")"
    output="$phase_dir/$name"
    if ((resume)) && [[ ! -s "$output/summary.json" ]]; then
        local archived
        if archived="$(python3 "$urp/FastV/experiments/pope_report.py" --archived-round "$repo" "$output")"; then
            output="$archived"
        fi
    fi
    if ((resume)) && [[ -s "$output/summary.json" ]]; then
        python3 -c 'import json, sys; row = json.load(open(sys.argv[1])); sys.exit(row["samples"] != 8910 or row["kept_visual_tokens"] != int(sys.argv[2]))' "$output/summary.json" "$count"
        printf "%s REUSE %s %s %s\n" "$(date -Is)" "$phase" "$repo" "$output"
        return
    fi
    mkdir -p "$(dirname -- "$output")"
    while :; do
        busy="$(nvidia-smi -i "$CUDA_VISIBLE_DEVICES" --query-compute-apps=pid --format=csv,noheader)"
        [[ -z "$busy" ]] && break
        printf "%s waiting for GPU %s, active PIDs: %s\n" "$(date -Is)" "$gpu_index" "$busy"
        sleep 30
    done
    printf "%s START %s %s %s\n" "$(date -Is)" "$phase" "$repo" "$output"
    "$urp/$repo/experiments/run_pope.sh" --model-size "${model[$phase]}" \
        --keep-tokens "$count" --output-dir "$output" "$@" > "$output.log" 2>&1
    test -s "$output/summary.json"
    printf "%s DONE %s %s %s\n" "$(date -Is)" "$phase" "$repo" "$output"
}

for phase in "${order[@]}"; do
    if ((!dry_run)); then
        if ((resume)) && grep -q " COMPLETE $phase$" "$master/run.log"; then
            continue
        fi
        printf "%s BEGIN %s\n" "$(date -Is)" "$phase"
        for repo in "${repos[@]}"; do
            if [[ "$phase" != a2 || "$repo" != FasterVLM ]]; then
                if ((resume)); then
                    mkdir -p "$(result_dir "$repo")"
                else
                    mkdir "$(result_dir "$repo")"
                fi
            fi
        done
    fi
    case "$phase" in
        m1|m2)
            run FastV "baseline_keep576/round1" 576 --strategy baseline
            for repo in "${repos[@]}"; do
                run "$repo" "keep288/round1" 288
            done
            ;;
        a4)
            for round in 1 2 3; do
                for repo in "${repos[@]}"; do
                    run "$repo" "keep64/round$round" 64
                done
                run VisPruner "important_only_keep64/round$round" 64 --important-ratio 1.0
                run VisPruner "important_random_keep64/seed$round" 64 --strategy important_random --seed "$round"
            done
            ;;
        a1)
            for keep in 144 58 29; do
                for repo in "${repos[@]}"; do
                    run "$repo" "keep$keep/round1" "$keep"
                done
            done
            ;;
        a2)
            for layer in 1 3 5; do
                run FastV "k${layer}_keep288/round1" 288 --layer "$layer"
            done
            for ratio in 0.25 0.75; do
                run VisPruner "r${ratio}_keep288/round1" 288 --important-ratio "$ratio"
            done
            ;;
        a3)
            for seed in 1 2 3; do
                for repo in "${repos[@]}"; do
                    run "$repo" "random_keep288/seed$seed" 288 --strategy random --seed "$seed"
                done
            done
            ;;
    esac
    if ((!dry_run)); then
        python3 "$urp/FastV/experiments/pope_report.py" "$phase" "${model[$phase]}" "$stamp"
        printf "%s COMPLETE %s\n" "$(date -Is)" "$phase"
    fi
done
