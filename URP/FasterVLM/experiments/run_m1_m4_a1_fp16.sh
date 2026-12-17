#!/usr/bin/env bash
project_root="$(cd "$(dirname "$0")/../.." && pwd)"
set -Eeuo pipefail

cd "$project_root"/FasterVLM
gpu_index="${1:-0}"
gpu_uuid="$(nvidia-smi -i "$gpu_index" --query-gpu=uuid --format=csv,noheader)"
: "${gpu_uuid:?GPU UUID is empty}"

export CUDA_VISIBLE_DEVICES="$gpu_uuid"
export HF_HOME="$project_root"/hf_cache
export HF_HUB_OFFLINE=1 HF_DATASETS_OFFLINE=1
export TMPDIR="$project_root/.runtime/tmp"
export PYTHONPATH="$PWD" PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1

run_dir="$PWD/experiments/results/m1_m4_a1_fp16_$(TZ=Asia/Shanghai date +%Y%m%d_%H%M%S)"
mkdir "$run_dir"
exec > >(tee "$run_dir/run.log") 2>&1
trap 'status=$?; echo "实验异常退出（状态码 $status），请查看日志。"; exit "$status"' ERR
echo "结果目录 $run_dir"
echo "GPU $gpu_index ($gpu_uuid)"
nvidia-smi -i "$gpu_index" > "$run_dir/gpu_before.txt"
git rev-parse HEAD > "$run_dir/git_revision.txt"
sha256sum experiments/m1_aokvqa.py experiments/m2_aokvqa.py experiments/m3_nocaps.py \
  llava/model/multimodal_encoder/clip_encoder.py > "$run_dir/source_sha256.txt"
.conda/bin/python -m pip freeze > "$run_dir/packages.txt"

check_summary() {
  .conda/bin/python - "$1" "$2" "$3" <<'PY'
import json
import sys
from pathlib import Path

path = Path(sys.argv[1])
size = int(sys.argv[2])
tokens = int(sys.argv[3])
data = json.loads(path.read_text(encoding="utf-8"))
samples = data.get("samples", data.get("sample_count"))
if samples != size or data.get("vision_encoder_dtype") != "torch.float16":
    raise SystemExit(f"Sample count or vision dtype mismatch: {path}")
if "reported_visual_tokens" in data:
    if data["reported_visual_tokens"] != [str(tokens)]:
        raise SystemExit(f"Visual token count mismatch: {path}")
elif data.get("kept_visual_tokens") != tokens:
    raise SystemExit(f"Visual token count mismatch: {path}")
print(f"核验通过 {path}", flush=True)
PY
}

run_aokvqa() {
  local experiment="$1" name="$2" tokens="$3" count="$4"
  echo "开始 $name，样本数 $count，保留 $tokens 个视觉 Token"
  .conda/bin/python -u "experiments/${experiment}_aokvqa.py" \
    --visual-token-num "$tokens" --limit "$count" --output-dir "$run_dir/$name"
  check_summary "$run_dir/$name/summary.json" "$count" "$tokens"
}

run_nocaps() {
  local name="$1" model="$2" count="$3" tokens="$4"
  echo "开始 $name，样本数 $count，保留 $tokens 个视觉 Token"
  .conda/bin/python -u experiments/m3_nocaps.py \
    --model-size "$model" --visual-token-num "$tokens" --test-size "$count" --output-dir "$run_dir/$name"
  check_summary "$run_dir/$name/summary.json" "$count" "$tokens"
}

# A-OKVQA each model is checked before its full runs.
run_aokvqa m1 m1_first5 288 5
for round in 1 2 3; do
  run_aokvqa m1 "m1_keep288_round$round" 288 1145
done

run_aokvqa m2 m2_first5 288 5
for round in 1 2 3; do
  run_aokvqa m2 "m2_keep288_round$round" 288 1145
done

# A1 50% reuses the M1 288-token runs.
for tokens in 144 58 29; do
  run_aokvqa m1 "a1_keep$tokens" "$tokens" 1145
done

run_nocaps m3_first5 7b 5 288
run_nocaps m3_full1000 7b 1000 288

# A1 NoCaps 50% reuses the M3 288-token run.
for tokens in 144 58 29; do
  run_nocaps "a1_nocaps_keep$tokens" 7b 1000 "$tokens"
done

run_nocaps m4_first5 13b 5 288
run_nocaps m4_full1000 13b 1000 288

echo "所有实验运行并完成结果核验。"
echo "结果目录 $run_dir"
