"""Recompute statistics from the archived per-round metrics with the standard library."""
import json
from collections import defaultdict
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parents[1]
METHODS = ["FastV", "FasterVLM", "VisPruner"]
TASKS = ["aokvqa", "nocaps", "pope"]
BUDGETS = [576, 288, 144, 58, 29]


def load(p):
    return json.loads(p.read_text(encoding="utf-8"))


def numbers(record):
    values = {}
    for key in ("timing", "score", "summary", "aggregate"):
        values.update(record.get(key, {}))
    q = values.get("quality", values.get("quality_x100"))
    if isinstance(q, dict):
        q = q["mean_f1_x100"]
    if q is None:
        q = values.get("cider_x100")
    if q is None:
        q = 100 * float(values.get("acc", values.get("accuracy")))
    result = dict(score=q, mean=values.get("mean_seconds", values.get("mean_generate_seconds")),
                  median=values.get("median_seconds", values.get("median_generate_seconds")),
                  peak=values.get("max_peak_allocated_mib", values.get("peak_allocated_mib")))
    splits = record.get("summary", {}).get("quality", {})
    if isinstance(splits, dict) and "splits" in splits:
        for name, part in splits["splits"].items():
            result[name] = part["f1_x100"]
    return result


def collect():
    groups = defaultdict(list)
    for method in METHODS:
        for path in sorted((ROOT / method / "results").glob("*/*/*/metrics.json")):
            exp, case, run = path.parts[-4:-1]
            record = load(path)
            cfg = record["configuration"]
            tag = ""
            if exp == "A2":
                tag = str(cfg["layer"])
            elif exp == "A3":
                tag = str(cfg["important_ratio"])
            elif exp == "A4":
                tag = "-".join(case.split("-")[2:-2])
            values = numbers(record)
            if any(x is None for x in values.values()):
                raise ValueError(f"Missing metric in {path}")
            groups[exp, method, cfg["dataset"], cfg["keep"], tag].append(values)
    return {k: {field: mean(v[field] for v in rows) for field in rows[0]} for k, rows in groups.items()}


if __name__ == "__main__":
    import csv
    import sys
    writer = csv.writer(sys.stdout, lineterminator="\n")
    fields = ("score", "mean", "median", "peak", "random", "popular", "adversarial")
    writer.writerow(("stage", "method", "task", "keep", "parameter", *fields))
    for key, row in collect().items():
        writer.writerow((*key, *(row.get(f, "") for f in fields)))
