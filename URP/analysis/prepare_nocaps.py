"""Rebuild the reference-only manifest locally. No images or predictions are exported."""
import hashlib
import json
from pathlib import Path

import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]


def main():
    meta = json.loads((ROOT / "analysis/nocaps_ids.json").read_text())
    ids = meta["image_ids"]
    wanted = set(ids)
    assert len(ids) == len(wanted) == 1000
    by_id = {}
    for shard in sorted((ROOT / "datasets/nocaps/hf_mm_eval_c65247e").glob("validation-*.parquet")):
        for row in pq.read_table(shard, columns=["id", "image_open_images_id", "answer"]).to_pylist():
            key = row["id"]
            if key in wanted:
                if key in by_id or len(row["answer"]) != 10:
                    raise ValueError(f"Invalid NoCaps references for image {key}")
                by_id[key] = (row["image_open_images_id"], row["answer"])
    if by_id.keys() != wanted:
        raise ValueError(f"Found {len(by_id)} of 1000 images. Check dataset version and shards.")
    triples = [[i, *by_id[i]] for i in ids]
    sha = hashlib.sha256(json.dumps(triples, ensure_ascii=False).encode()).hexdigest()
    if sha != meta["references_sha256"]:
        raise ValueError("Reference annotations differ from the original validation split")
    out = ROOT / ".runtime/nocaps_reference.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    payload = dict(seed=45, prompt="Describe the image in one sentence.", max_new_tokens=64,
                   samples=[dict(image_id=i, open_images_id=oid, references=refs) for i, oid, refs in triples])
    out.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    print(out, sha)


if __name__ == "__main__":
    main()
