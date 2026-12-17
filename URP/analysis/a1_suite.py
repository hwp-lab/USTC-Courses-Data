"""Serial A1 random-token sweeps. Run with the system Python; children use each repo's .conda."""
import argparse
import csv
from datetime import datetime
import fcntl
import hashlib
import json
import logging
import math
import os
from pathlib import Path
import re
import shlex
import statistics
import subprocess
import sys

METHODS = ("FastV", "FasterVLM", "VisPruner")
DATASETS = {"aokvqa": 1145, "nocaps": 1000, "pope": 8910}
BUDGETS = (144, 58, 29)
SEEDS = (1, 2, 3)
ROOT = Path(globals().get("METHOD_ROOT", Path(__file__).resolve().parents[1] / "FastV"))
URP = ROOT.parent


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save(path, value):
    temporary = path.with_name(path.name + ".part")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def group(repo, dataset, keep):
    return repo / "experiments/results/A1" / f"A1-{repo.name}-{keep}-{dataset}"


def command(repo, dataset, keep, seed, output, smoke):
    count = 5 if smoke else DATASETS[dataset]
    if dataset == "pope":
        args = ["bash", "experiments/run_pope.sh", "--model-size", "7b",
                "--keep-tokens", str(keep), "--layer", "2", "--important-ratio", "0.5",
                "--strategy", "random", "--seed", str(seed), "--output-dir", str(output)]
        if smoke:
            args += ["--limit", "5"]
        return args
    return [str(repo / ".conda/bin/python"), "-u", "experiments/a1_random.py",
            "--dataset", dataset, "--keep-tokens", str(keep), "--seed", str(seed),
            "--limit", str(count), "--output-dir", str(output)]


def jobs(phase):
    for dataset in DATASETS:
        for keep in BUDGETS:
            for seed in ((1,) if phase == "smoke" else SEEDS):
                yield dataset, keep, seed


def fingerprint(repo):
    files = list((repo / "experiments").glob("*.py")) + list((repo / "experiments").glob("*.sh"))
    for prefix in ("", "src/LLaVA/"):
        files += list((repo / prefix / "llava/model").glob("llava_arch.py"))
        files += list((repo / prefix / "llava/model/multimodal_encoder").glob("clip_encoder.py"))
    return {str(p.relative_to(repo)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(set(files))}


def environment(repo, gpu):
    env = dict(os.environ)
    env.update(CUDA_VISIBLE_DEVICES=gpu, PYTHONPATH=os.pathsep.join(map(str, [repo, repo / "src/LLaVA", repo / "src/transformers/src"])),
               HF_HOME=str(URP / "hf_cache"), HF_HUB_OFFLINE="1",
               HF_DATASETS_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
               TMPDIR=str(URP / ".runtime/tmp"), TMP=str(URP / ".runtime/tmp"), TEMP=str(URP / ".runtime/tmp"),
               PIP_CACHE_DIR=str(URP / ".runtime/pip_cache"),
               PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1",
               OMP_NUM_THREADS="2", MKL_NUM_THREADS="2", OPENBLAS_NUM_THREADS="2")
    return env


def gpu_uuid(gpu):
    value = subprocess.check_output(
        ["nvidia-smi", "-i", gpu, "--query-gpu=uuid", "--format=csv,noheader"], text=True).strip()
    if not re.fullmatch(r"GPU-[a-zA-Z0-9-]+", value):
        raise RuntimeError(f"Select exactly one GPU, got {value!r}")
    return value


def idle(gpu):
    pids = subprocess.check_output(
        ["nvidia-smi", "-i", gpu, "--query-compute-apps=pid", "--format=csv,noheader"], text=True).strip()
    if pids:
        raise RuntimeError(f"GPU {gpu} is in use (PIDs {pids}); stopped before starting another evaluation")


def preflight(repo):
    required = [
        repo / ".conda/bin/python", repo / "experiments/a1_random.py",
        repo / "experiments/run_pope.sh", URP / "models/llava-v1.5-7b/config.json",
        URP / "FastV/data/aokvqa/validation",
        URP / "datasets/nocaps/hf_mm_eval_c65247e",
        URP / "datasets/pope/llava_pope_test.jsonl",
        URP / ".runtime/nocaps_reference.json",
        URP / "hf_cache", Path(str(URP / ".runtime/tmp")), Path(str(URP / ".runtime/pip_cache")),
    ]
    for path in required:
        if not path.exists():
            raise FileNotFoundError(path)
    for keep in BUDGETS:
        for dataset in DATASETS:
            path = group(repo, dataset, keep)
            if path.exists() and not (path / "run_manifest.json").is_file():
                raise RuntimeError(f"Existing results without this suite's manifest: {path}")


def metrics(repo, dataset, keep, seed, output, smoke):
    expected = 5 if smoke else DATASETS[dataset]
    if dataset == "pope":
        data = read(output / "summary.json")
        assert data["samples"] == expected and data["warmup_samples"] == 5
        assert data["kept_visual_tokens"] == keep and data["model_size"] == "7b"
        assert data["vision_encoder_dtype"] == "torch.float16"
        assert data["case"]["strategy"] == "random" and data["case"]["seed"] == seed
        assert data["selection"]["calls"] == expected + 5
        rows = [json.loads(line) for line in (output / "predictions.jsonl").read_text().splitlines()]
        manifest = [json.loads(line) for line in
                    (URP / "datasets/pope/llava_pope_test.jsonl").read_text().splitlines()]
        assert [r["question_id"] for r in rows] == [r["question_id"] for r in manifest[:expected]]
        assert {r["visual_token_count"] for r in rows} == {keep}
        if smoke:
            assert data["quality"]["invalid_answers"] < expected
        quality = data["quality"]["mean_f1_x100"]
        if not smoke:
            assert set(data["quality"]["splits"]) == {"random", "popular", "adversarial"}
        extra = {name + "_f1": data["quality"]["splits"].get(name, {}).get("f1_x100")
                 for name in ("random", "popular", "adversarial")}
        metric = "mean_F1_x100"
        timing = data
    else:
        meta = read(output / "a1_metadata.json")
        if repo.name == "FastV":
            assert (meta["seed"], meta["retained_tokens"], meta["status"]) == (seed, keep, "complete")
            assert len(meta["first_selected_indices"]) == keep
            assert meta["selection_calls"] >= expected + 5
            data = read(output / "fastv.json")
            timing = read(output / "fastv.json.timing.json")
        elif repo.name == "FasterVLM":
            assert (meta["seed"], meta["retain_tokens"], meta["calls"]) == (seed, keep, expected + 5)
            data = read(output / "summary.json")
            timing = data
        else:
            assert (meta["selection_seed"], meta["retained_tokens"], meta["status"]) == (seed, keep, "complete")
            assert meta["selection_calls"] == expected + 5
            path = output / ("evaluation/summary.json" if dataset == "aokvqa" else "vispruner.json")
            data = read(path)
            timing = data if dataset == "aokvqa" else read(output / "vispruner.json.timing.json")
        if dataset == "aokvqa":
            if repo.name == "FastV":
                assert len(data["output"]) == len(data["labels"]) == expected
                quality = 100 * float(data["acc"])
            else:
                assert data["samples"] == expected
                assert {str(v) for v in data["reported_visual_tokens"]} == {str(keep)}
                quality = 100 * data["accuracy"]
            metric = "accuracy_percent"
        else:
            assert data["sample_count"] == expected
            if repo.name == "FasterVLM":
                rows = [json.loads(line) for line in (output / "predictions.jsonl").read_text().splitlines()]
            else:
                rows = data["samples"]
            reference = read(URP / ".runtime/nocaps_reference.json")
            assert [r["image_id"] for r in rows] == [r["image_id"] for r in reference["samples"][:expected]]
            quality, metric = data["cider_x100"], "CIDEr_x100"
        extra = {}
    mean = timing.get("mean_seconds", timing.get("mean_generate_seconds"))
    median = timing.get("median_seconds", timing.get("median_generate_seconds"))
    peak = timing["max_peak_allocated_mib"]
    for value in (mean, median, peak):
        assert isinstance(value, (int, float)) and math.isfinite(value) and value > 0
    if not smoke:
        assert quality is not None and math.isfinite(quality)
    return dict(method=repo.name, dataset=dataset, model="LLaVA-1.5-7B", strategy="random",
                keep_tokens=keep, seed=seed, samples=expected, warmup_samples=5,
                quality_metric=metric, quality=quality, mean_seconds=mean, median_seconds=median,
                max_peak_allocated_mib=peak, **extra, result=str(output))


def tabulate(path, rows):
    columns = list(dict.fromkeys(key for row in rows for key in row))
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns, delimiter="\t")
        writer.writeheader()
        writer.writerows(rows)


def summarize(repo, run_id):
    records, groups = [], []
    for dataset in DATASETS:
        for keep in BUDGETS:
            directory = group(repo, dataset, keep)
            runs = [metrics(repo, dataset, keep, seed, directory / f"seed{seed}", False)
                    for seed in SEEDS]
            averages = {key: statistics.mean(row[key] for row in runs)
                        for key in ("quality", "mean_seconds", "median_seconds", "max_peak_allocated_mib")}
            if dataset == "pope":
                averages.update({key: statistics.mean(row[key] for row in runs)
                                 for key in ("random_f1", "popular_f1", "adversarial_f1")})
            summary = dict(experiment="A1", method=repo.name, dataset=dataset, keep_tokens=keep,
                           model="LLaVA-1.5-7B", strategy="random", seeds=list(SEEDS),
                           run_id=run_id, rounds=3, quality_metric=runs[0]["quality_metric"],
                           **averages, aggregation="Arithmetic mean of the three per-seed statistics",
                           runs=runs)
            save(directory / "summary.json", summary)
            records += runs
            groups.append({k: v for k, v in summary.items() if k not in ("runs", "seeds")})
    return records, groups


def single(args, run_id, logger):
    repo = ROOT
    preflight(repo)
    gpu = gpu_uuid(args.gpu)
    env = environment(repo, gpu)
    lock_path = Path(str(URP / ".runtime/tmp")) / f"urp_a1_{gpu}.lock"
    with lock_path.open("a") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        idle(gpu)
        provenance = {"run_id": run_id, "method": repo.name, "model": "LLaVA-1.5-7B",
                      "budgets": list(BUDGETS), "seeds": list(SEEDS), "sources": fingerprint(repo)}
        meta_dir = repo / "experiments/results" / f"a1_random_budgets_{run_id}"
        meta_dir.mkdir(parents=True, exist_ok=True)
        handler = logging.FileHandler(meta_dir / "run.log", encoding="utf-8")
        logger.addHandler(handler)
        for dataset in DATASETS:
            for keep in BUDGETS:
                directory = group(repo, dataset, keep)
                manifest = directory / "run_manifest.json"
                if manifest.exists():
                    if read(manifest) != provenance:
                        raise RuntimeError(f"Different run ID or modified sources: {manifest}")
                    if not args.resume:
                        raise RuntimeError(f"Results already initialized; pass --resume --run-id {run_id}")
                else:
                    directory.mkdir(parents=True, exist_ok=True)
                    save(manifest, provenance)
        save(meta_dir / "gpu.json", {"gpu": gpu, "environment": {k: env[k] for k in
             ("CUDA_VISIBLE_DEVICES", "HF_HOME", "TMPDIR", "PIP_CACHE_DIR")}})
        (meta_dir / "git_revision.txt").write_text(subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=repo, text=True), encoding="utf-8")
        with (meta_dir / "packages.txt").open("w", encoding="utf-8") as stream:
            subprocess.run([str(repo / ".conda/bin/python"), "-m", "pip", "freeze"],
                           cwd=repo, env=env, stdout=stream, check=True)
        phases = ("smoke", "full") if args.phase == "all" else (args.phase,)
        for phase in phases:
            if phase == "full":
                for dataset, keep, seed in jobs("smoke"):
                    metrics(repo, dataset, keep, seed, group(repo, dataset, keep) / "smoke_seed1", True)
            for dataset, keep, seed in jobs(phase):
                directory = group(repo, dataset, keep)
                name = "smoke_seed1" if phase == "smoke" else f"seed{seed}"
                output = directory / name
                done = output / "a1_metrics.json"
                if done.exists():
                    record = metrics(repo, dataset, keep, seed, output, phase == "smoke")
                    logger.info("REUSE %s", output)
                    continue
                if output.exists():
                    archived = output.with_name(name + ".incomplete_" + datetime.now().strftime("%Y%m%d_%H%M%S"))
                    output.rename(archived)
                    logger.info("Preserved incomplete run: %s", archived)
                idle(gpu)
                cmd = command(repo, dataset, keep, seed, output, phase == "smoke")
                logger.info("START %s %s", phase, output)
                with (directory / (name + ".log")).open("w", encoding="utf-8") as stream:
                    stream.write(shlex.join(cmd) + "\n")
                    stream.flush()
                    subprocess.run(cmd, cwd=repo, env=env, stdout=stream, stderr=subprocess.STDOUT, check=True)
                record = metrics(repo, dataset, keep, seed, output, phase == "smoke")
                save(done, record)
                logger.info("DONE %s", output)
        if "full" in phases:
            rounds, summaries = summarize(repo, run_id)
            tabulate(meta_dir / "rounds.tsv", rounds)
            tabulate(meta_dir / "comparison.tsv", summaries)
        (meta_dir / f"completed_{args.phase}").write_text("0\n")
        logger.info("COMPLETE %s %s", repo.name, args.phase)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gpu", default="0", help="Physical GPU index or GPU UUID")
    parser.add_argument("--run-id", help="Use the same ID with --resume")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--phase", choices=("all", "smoke", "full"), default="all")
    parser.add_argument("--dry-run", action="store_true", help="Print all commands; no GPU or filesystem writes")
    parser.add_argument("--all-methods", action="store_true")
    args = parser.parse_args()
    if args.resume and not args.run_id:
        parser.error("--resume requires --run-id")
    run_id = args.run_id or datetime.now().strftime("%Y%m%d_%H%M%S")
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}", run_id):
        parser.error("Invalid --run-id")
    repos = [URP / m for m in METHODS] if args.all_methods else [ROOT]
    if ROOT.name not in METHODS:
        parser.error("Keep this script in METHOD/experiments/")
    if args.dry_run:
        phases = ("smoke", "full") if args.phase == "all" else (args.phase,)
        for phase in phases:
            for repo in repos:
                for dataset, keep, seed in jobs(phase):
                    output = group(repo, dataset, keep) / ("smoke_seed1" if phase == "smoke" else f"seed{seed}")
                    print(f"{phase}\t{repo.name}\t{dataset}\t{keep}\t{seed}\t{shlex.join(command(repo, dataset, keep, seed, output, phase == 'smoke'))}")
        return
    logger = logging.getLogger("A1")
    logger.setLevel(logging.INFO)
    stream = logging.StreamHandler(sys.stdout)
    stream.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    logger.addHandler(stream)
    logger.info("RUN_ID=%s; resume with --run-id %s --resume", run_id, run_id)
    if args.all_methods:
        for repo in repos:
            preflight(repo)
        phases = ("smoke", "full") if args.phase == "all" else (args.phase,)
        master = ROOT / "experiments/results" / f"a1_random_budgets_{run_id}"
        master.mkdir(parents=True, exist_ok=True)
        logger.addHandler(logging.FileHandler(master / "all_methods.log", encoding="utf-8"))
        for phase in phases:
            for repo in repos:
                child = [sys.executable, str(repo / "experiments/a1_suite.py"), "--gpu", args.gpu,
                         "--run-id", run_id, "--phase", phase]
                # The full phase must reuse manifests initialized by the smoke phase.
                if args.resume or phase == "full":
                    child.append("--resume")
                logger.info("BEGIN %s %s", repo.name, phase)
                subprocess.run(child, check=True)
        if "full" in phases:
            rounds, summaries = [], []
            for repo in repos:
                r, s = summarize(repo, run_id)
                rounds += r
                summaries += s
            tabulate(master / "all_methods_rounds.tsv", rounds)
            tabulate(master / "all_methods_comparison.tsv", summaries)
        (master / f"all_methods_completed_{args.phase}").write_text("0\n")
        logger.info("ALL METHODS COMPLETE: %s", master)
    else:
        single(args, run_id, logger)


if __name__ == "__main__":
    main()
