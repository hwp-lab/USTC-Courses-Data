"""CPU-only protocol, result validation, and report generation."""
import csv
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import statistics

VERSION = 1
METHODS = ("FasterVLM", "VisPruner")
KEEPS = (576, 288, 58)
MODES = ("natural", "fixed32")


def now():
    return datetime.now(timezone.utc).isoformat()


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":")).encode()).hexdigest()


def file_sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def save(path, data):
    path = Path(path)
    temp = path.with_name(path.name + ".part")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def percentile(values, p):
    values = sorted(values)
    pos = (len(values) - 1) * p
    lo, hi = math.floor(pos), math.ceil(pos)
    return values[lo] + (values[hi] - values[lo]) * (pos - lo)


def statistics_for(rows):
    times = [r["generate_seconds"] for r in rows]
    return {"samples": len(rows), "mean_seconds": statistics.mean(times),
            "median_seconds": statistics.median(times), "p90_seconds": percentile(times, .9),
            "mean_generated_tokens": statistics.mean(r["generated_tokens"] for r in rows),
            "max_peak_allocated_mib": max(r["peak_allocated_mib"] for r in rows)}


def split_generated_ids(token_ids, decoder_calls, bos_id):
    """HF 4.37.2's inputs_embeds entry can prepend one synthetic BOS ID."""
    prefix = len(token_ids) - decoder_calls
    require(prefix in (0, 1), "Unexpected output prefix length")
    require(prefix == 0 or token_ids[0] == bos_id, "Unexpected output prefix: not the configured BOS")
    return token_ids[prefix:], token_ids[:prefix]


def job_key(job):
    return f'{job["method"]}_keep{job["keep"]}_{job["mode"]}_round{job["round"]}'


def schedule(rounds=3):
    configs = [(m, k) for k in KEEPS for m in METHODS]
    jobs = []
    for r in range(rounds):
        shift = (2 * r) % 6
        ordered = configs[shift:] + configs[:shift]
        modes = MODES if r % 2 == 0 else tuple(reversed(MODES))
        for mode in modes:
            for method, keep in ordered:
                jobs.append(dict(method=method, keep=keep, mode=mode, round=r + 1))
    return jobs


def expected_ids(manifest):
    return manifest["sample_ids"][:manifest["measure_count"]]


def validate_attempt(attempt, job, manifest, need_exit=True):
    attempt = Path(attempt)
    meta = read(attempt / "metadata.json")
    require(meta["job"] == job, "Job/configuration mismatch")
    require(meta["manifest_sha256"] == digest(manifest), "Run manifest mismatch")
    require(meta["gpu_uuid"] == manifest["gpu_uuid"], "GPU UUID mismatch")
    require(meta["vision_dtype"] == "torch.float16", "Vision encoder must be FP16")
    require(meta["quantization"] == {"load_in_4bit": True, "quant_type": "nf4",
            "double_quant": True, "compute_dtype": "torch.float16"}, "Quantization mismatch")
    require(meta["backend"] == manifest["attention_backend"], "Attention backend mismatch")
    require(meta["lm_attention_classes"] and all(
        "Sdpa" in name if manifest["attention_backend"] == "sdpa" else name.endswith("LlamaAttention")
        for name in meta["lm_attention_classes"]), "Unexpected LLM attention implementation")
    require(meta["generation"]["use_cache"] is True, "KV cache must be enabled")
    require(meta["batch_size"] == 1 and meta["generation"]["do_sample"] is False
            and meta["generation"]["num_beams"] == 1, "Decoding configuration mismatch")
    require(meta["generation"]["return_dict_in_generate"] is False, "Unexpected output-return mode")
    require(meta["generation"]["max_new_tokens"] == (32 if job["mode"] == "fixed32" else 64), "Max length mismatch")
    if job["mode"] == "fixed32":
        require(meta["generation"]["min_new_tokens"] == 32
                and meta["generation"]["eos_token_id"] is None
                and meta["model_generation_eos_token_id"] is None
                and not meta["stopping_criteria"], "Fixed32 still has an early-stop path")
    require(meta["visual_pruning_disabled"] == (job["keep"] == 576), "Baseline path mismatch")
    if "environment_versions" in manifest:
        require(meta["versions"] == manifest["environment_versions"][job["method"]], "Software version mismatch")
    rows = [json.loads(line) for line in (attempt / "predictions.jsonl").read_text().splitlines()]
    require([r["image_id"] for r in rows] == expected_ids(manifest), "Sample count/order mismatch")
    warmup = [json.loads(line) for line in (attempt / "warmup.jsonl").read_text().splitlines()]
    require([r["image_id"] for r in warmup] == manifest["warmup_ids"], "Warmup must use five separate calls")
    for row in warmup + rows:
        require(row["job"] == job, "Per-image configuration mismatch")
        require(row["visual_tokens"] == row["observed_visual_tokens"] == job["keep"], "Visual token mismatch")
        prefix = row["sequence_prefix_ids"]
        require(len(prefix) in (0, 1) and (not prefix or prefix == [meta["generation"]["bos_token_id"]]),
                "Unexpected returned sequence prefix")
        require(row["generated_tokens"] == row["decoder_forward_calls"]
                and row["raw_sequence_length"] == row["generated_tokens"] + len(prefix),
                "Inconsistent generated length after removing verified BOS")
        require(row["cache_observed"] is True, "Actual decoder KV cache mismatch")
        require(row["vision_attention_output"] == (job["keep"] != 576), "Visual attention path mismatch")
        n = row["generated_tokens"]
        require(n == 32 if job["mode"] == "fixed32" else 1 <= n <= 64, "Generated length mismatch")
        require(not row["validation_errors"], "Per-image validation error")
    for row in rows:
        for key in ("generate_seconds", "peak_allocated_mib"):
            require(isinstance(row[key], (int, float)) and math.isfinite(row[key]) and row[key] > 0,
                    f"Invalid {key}")
        if job["mode"] == "natural":
            require(isinstance(row["prediction"], str) and bool(row["prediction"]), "Empty natural caption")
    summary = read(attempt / "summary.json")
    calculated = statistics_for(rows)
    for key, value in calculated.items():
        require(math.isclose(summary[key], value, rel_tol=1e-10, abs_tol=1e-10), f"Summary mismatch: {key}")
    if need_exit:
        require(read(attempt / "exit.json")["exit_code"] == 0, "Process did not exit successfully")
    return {**job, **calculated, "cider_x100": summary.get("cider_x100"),
            "scoring_error": summary.get("scoring_error", ""),
            "model_loaded_allocated_mib": meta["model_loaded_allocated_mib"], "attempt": str(attempt)}


def paired(row, baseline):
    out = {}
    for name in ("mean", "median", "p90"):
        current, base = row[name + "_seconds"], baseline[name + "_seconds"]
        out[name + "_latency_change_pct"] = (current / base - 1) * 100
        out[name + "_speedup"] = base / current
    current, base = row["max_peak_allocated_mib"], baseline["max_peak_allocated_mib"]
    out["memory_change_mib"] = current - base
    out["memory_change_pct"] = (current / base - 1) * 100
    return out


def csv_write(path, rows):
    columns = list(dict.fromkeys(k for row in rows for k in row))
    temp = Path(str(path) + ".part")
    with temp.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
    temp.replace(path)


def collect(out, manifest):
    completed, pending = [], []
    for job in manifest["schedule"]:
        directory = out / "runs" / job_key(job)
        valid, issues = [], []
        for attempt in sorted(directory.glob("attempt*")):
            if not (attempt / "complete.json").exists():
                continue
            try:
                valid.append(validate_attempt(attempt, job, manifest))
            except Exception as exc:
                issues.append(f"{attempt.name}: {exc}")
        if valid:
            completed.append(valid[-1])
        else:
            failures = list(directory.glob("attempt*/failure.json"))
            if failures:
                issues.append(str(read(failures[-1]).get("error")))
            pending.append({**job, "status": "failed" if list(directory.glob("attempt*")) else "pending",
                            "reason": "; ".join(issues) or "No validated completed attempt"})
    return completed, pending


def report(out, manifest):
    completed, pending = collect(out, manifest)
    bases = {(r["method"], r["mode"], r["round"]): r for r in completed if r["keep"] == 576}
    rows = []
    for row in completed:
        base = bases.get((row["method"], row["mode"], row["round"]))
        rows.append({**row, "baseline_attempt": base["attempt"] if base else "",
                     **(paired(row, base) if base else {})})
    csv_write(out / "summary.csv", rows)
    csv_write(out / "pending.csv", pending or [{"status": "all_complete"}])
    lines = ["# NoCaps 7B supplementary latency", "",
             f"Validated {len(completed)}/{len(manifest['schedule'])} rounds; missing/failed {len(pending)}.",
             f"GPU: {manifest['gpu_name']} / {manifest['gpu_uuid']}. Measured images: {manifest['measure_count']}; five separate warmups.",
             "", "Times are CUDA-synchronized model.generate wall time including vision/pruning; loading, I/O, preprocessing, tokenization, logging and scoring are excluded.",
             "Each round below is paired only with the same implementation, generation setting and repetition's 576-token baseline.",
             "Latency change (%) = 100 × (pruned/base − 1); speedup = base/pruned; memory change = pruned − base (MiB), percent = 100 × (pruned/base − 1). Negative change is a reduction.",
             "P90 uses linear interpolation at (N−1)×0.9. Aggregate values are means of per-round statistics; SD is sample standard deviation. Paired ratios are averaged only over available matched rounds.",
             "Fixed32 is efficiency-only. Natural stopping includes EOS in the generated token count. Baseline vision attention=False; pruning vision attention=True; LLM attention output=False for all."]
    for mode in MODES:
        lines += ["", "## " + mode, "", "| Method | Visual tokens | Valid rounds | Mean ± SD (s) | Median ± SD (s) | P90 mean (s) | Mean generated tokens | Peak allocated mean (MiB) | Median change % | Median speedup | Memory change % |", "| --- | ---: | ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
        for method in METHODS:
            for keep in KEEPS:
                group = [r for r in rows if (r["method"], r["mode"], r["keep"]) == (method, mode, keep)]
                if not group:
                    lines.append(f"| {method} | {keep} | 0 | — | — | — | — | — | — | — | — |")
                    continue
                def avg(key):
                    v = [r[key] for r in group if key in r]
                    return f"{statistics.mean(v):.4f}" if v else "—"
                def spread(key):
                    v = [r[key] for r in group]
                    return f"{statistics.mean(v):.4f} ± {statistics.stdev(v) if len(v)>1 else 0:.4f}"
                lines.append(f"| {method} | {keep} | {len(group)} | {spread('mean_seconds')} | {spread('median_seconds')} | {avg('p90_seconds')} | {avg('mean_generated_tokens')} | {avg('max_peak_allocated_mib')} | {avg('median_latency_change_pct')} | {avg('median_speedup')} | {avg('memory_change_pct')} |")
        lines += ["", "| Method | Tokens | Round | Mean / median / P90 (s) | Mean output tokens | Peak MiB | Median speedup |", "| --- | ---: | ---: | --- | ---: | ---: | ---: |"]
        for r in rows:
            if r["mode"] == mode:
                speed = f"{r['median_speedup']:.4f}" if "median_speedup" in r else "—"
                lines.append(f"| {r['method']} | {r['keep']} | {r['round']} | {r['mean_seconds']:.4f} / {r['median_seconds']:.4f} / {r['p90_seconds']:.4f} | {r['mean_generated_tokens']:.2f} | {r['max_peak_allocated_mib']:.2f} | {speed} |")
    lines += ["", "## Failed or pending", ""]
    lines += [f"- {job_key(r)}: {r['status']}; {r['reason']}" for r in pending] or ["None."]
    scoring_errors = [r for r in rows if r.get("scoring_error")]
    if scoring_errors:
        lines += ["", "## Offline scoring warnings", ""]
        lines += [f"- {job_key(r)}: {r['scoring_error']} (timing remains validated)" for r in scoring_errors]
    temp = out / "summary.md.part"
    temp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    temp.replace(out / "summary.md")
    return completed, pending
