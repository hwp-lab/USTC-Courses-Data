"""Run the NoCaps evaluation on a fixed random sample of 1000 images."""

import json
import random
import sys
from pathlib import Path

import pyarrow.parquet as pq

import nocaps_full


SEED = 45
SAMPLE_COUNT = 1000
TOTAL_COUNT = 4500

SAMPLE_FILE = Path(__file__).resolve().parents[2] / "analysis/nocaps_ids.json"


def select_image_ids():
    """Create or verify the fixed sample list."""
    shards = sorted(nocaps_full.DATA_DIR.glob("validation-*.parquet"))

    all_ids = []
    for shard in shards:
        table = pq.read_table(shard, columns=["id"])
        all_ids.extend(table.column("id").to_pylist())

    if len(all_ids) != TOTAL_COUNT or len(set(all_ids)) != TOTAL_COUNT:
        raise ValueError("NoCaps 数据集应包含 4500 个不重复的图片 ID")

    # 排序使抽样结果不依赖 Parquet 文件中的行顺序。
    selected_ids = sorted(
        random.Random(SEED).sample(sorted(all_ids), SAMPLE_COUNT)
    )

    manifest = {
        "seed": SEED,
        "sample_count": SAMPLE_COUNT,
        "total_count": TOTAL_COUNT,
        "sampling": "Python random.sample without replacement; IDs sorted as strings",
        "image_ids": selected_ids,
    }

    existing = json.loads(SAMPLE_FILE.read_text(encoding="utf-8"))
    if any(existing.get(k) != v for k, v in manifest.items()):
        raise ValueError("NoCaps seed-45 sample IDs differ from the archived split")
    return set(selected_ids)


def main():
    selected_ids = select_image_ids()
    original_iter_rows = nocaps_full.iter_rows

    def iter_selected_rows(shards, columns, limit):
        """按原数据顺序遍历，只返回抽中的 1000 张图片。"""
        found = 0

        for row in original_iter_rows(shards, columns, TOTAL_COUNT):
            if row["id"] in selected_ids:
                yield row
                found += 1

        if found != SAMPLE_COUNT:
            raise ValueError(f"应读取 1000 张图片，实际读取 {found} 张")

    nocaps_full.iter_rows = iter_selected_rows

    # 原脚本根据 limit 设置预期输出数量。
    sys.argv[0] = "nocaps_full.py"
    sys.argv.extend(["--limit", str(SAMPLE_COUNT)])

    print(f"抽样种子：{SEED}")
    print(f"抽样数量：{SAMPLE_COUNT}")
    print(f"ID 清单：{SAMPLE_FILE}")

    nocaps_full.main()


if __name__ == "__main__":
    main()
