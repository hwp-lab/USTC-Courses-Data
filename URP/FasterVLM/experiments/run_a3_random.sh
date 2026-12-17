#!/usr/bin/env bash
project_root="$(cd "$(dirname "$0")/../.." && pwd)"
set -Eeuo pipefail
cd "$project_root"/FasterVLM

gpu_index="${1:-0}"
export CUDA_VISIBLE_DEVICES="$(nvidia-smi -i "$gpu_index" --query-gpu=uuid --format=csv,noheader)"
: "${CUDA_VISIBLE_DEVICES:?GPU UUID is empty}"
export HF_HOME="$project_root"/hf_cache HF_HUB_OFFLINE=1 HF_DATASETS_OFFLINE=1
export TMPDIR="$project_root/.runtime/tmp" PYTHONPATH="$PWD" PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1

run_dir="$PWD/experiments/results/a3_fp16_llava7b_aokvqa_nocaps_$(TZ=Asia/Shanghai date +%Y%m%d_%H%M%S)"
mkdir "$run_dir"
exec > >(tee "$run_dir/run.log") 2>&1
trap 'status=$?; echo "实验退出（状态码 $status），请查看日志。"; exit "$status"' ERR
echo "结果目录 $run_dir"
nvidia-smi -i "$gpu_index" > "$run_dir/gpu_before.txt"
git rev-parse HEAD > "$run_dir/git_revision.txt"
sha256sum experiments/a3_random.py experiments/m1_aokvqa.py experiments/m3_nocaps.py \
  llava/model/multimodal_encoder/clip_encoder.py > "$run_dir/source_sha256.txt"
.conda/bin/python -m pip freeze > "$run_dir/packages.txt"

for task in aokvqa nocaps; do
  if [ "$task" = aokvqa ]; then count=1145; else count=1000; fi
  echo "开始 $task 前 5 样本验证"
  .conda/bin/python -u experiments/a3_random.py --task "$task" --seed 1 --limit 5 \
    --output-dir "$run_dir/${task}_first5_seed1"
  for seed in 1 2 3; do
    echo "开始 $task，seed $seed"
    .conda/bin/python -u experiments/a3_random.py --task "$task" --seed "$seed" --limit "$count" \
      --output-dir "$run_dir/${task}_seed$seed"
  done
done

.conda/bin/python - "$run_dir" <<'PYTHON'
import json
import statistics
import sys
from pathlib import Path

root = Path(sys.argv[1])
report = {}
for task in ("aokvqa", "nocaps"):
    runs = []
    first_ids = None
    digests = set()
    for seed in (1, 2, 3):
        directory = root / f"{task}_seed{seed}"
        summary = json.loads((directory / "summary.json").read_text())
        meta = json.loads((directory / "a3_metadata.json").read_text())
        rows = [json.loads(line) for line in (directory / "predictions.jsonl").read_text().splitlines()]
        expected = 1145 if task == "aokvqa" else 1000
        assert meta["seed"] == seed and meta["calls"] == expected + 5
        assert len(rows) == expected and summary["vision_encoder_dtype"] == "torch.float16"
        ids = [row["index" if task == "aokvqa" else "image_id"] for row in rows]
        if first_ids is None:
            first_ids = ids
        assert ids == first_ids
        digests.add(meta["selection_sha256"])
        runs.append({
            "seed": seed,
            "quality": summary["accuracy"] * 100 if task == "aokvqa" else summary["cider_x100"],
            "mean_seconds": summary["mean_generate_seconds"] if task == "aokvqa" else summary["mean_seconds"],
            "max_peak_allocated_mib": summary["max_peak_allocated_mib"],
        })
    assert len(digests) == 3
    report[task] = {
        "quality_metric": "accuracy_percent" if task == "aokvqa" else "CIDEr_x100",
        "runs": runs,
        "mean_quality": statistics.mean(row["quality"] for row in runs),
        "mean_seconds": statistics.mean(row["mean_seconds"] for row in runs),
        "mean_peak_allocated_mib": statistics.mean(row["max_peak_allocated_mib"] for row in runs),
    }

with (root / "a3_summary.json").open("x", encoding="utf-8") as stream:
    json.dump(report, stream, ensure_ascii=False, indent=2)
    stream.write("\n")
print(json.dumps(report, ensure_ascii=False, indent=2))
PYTHON

echo "A3 两个数据集均已完成。"
echo "结果目录 $run_dir"
