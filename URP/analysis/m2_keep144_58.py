"""M2 LLaVA-13B 144/58-token quality sweep; shared GPU, serial execution."""
import argparse
import csv
from datetime import datetime, timezone, timedelta
import fcntl
import hashlib
import json
import logging
import math
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import time

ROOT = Path(globals().get("METHOD_ROOT", Path(__file__).resolve().parents[1] / "FastV"))
URP = ROOT.parent
METHODS = ("FastV", "FasterVLM", "VisPruner")
DATASETS = {"aokvqa": 1145, "nocaps": 1000, "pope": 8910}
BUDGETS = (144, 58)
MODEL = URP / "models/llava-v1.5-13b"
REFERENCE = URP / ".runtime/nocaps_reference.json"


def now():
    return datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save(path, value):
    temporary = path.with_name(path.name + ".part")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def group(repo, dataset, keep):
    return repo / "experiments/results/M2" / f"M2-{repo.name}-{keep}-{dataset}"


def command(repo, dataset, keep, output, smoke):
    n = 5 if smoke else DATASETS[dataset]
    python = str(repo / ".conda/bin/python")
    if dataset == "pope":
        cmd = ["bash", "experiments/run_pope.sh", "--model-size", "13b",
               "--keep-tokens", str(keep), "--layer", "2", "--important-ratio", "0.5",
               "--strategy", "original", "--output-dir", str(output)]
        return cmd + (["--limit", "5"] if smoke else [])
    if dataset == "aokvqa":
        if repo.name == "FastV":
            return [python, "-u", "experiments/aokvqa_full_timing.py", "--model-path", str(MODEL),
                    "--use-fast-v", "--fast-v-inplace", "--fast-v-sys-length", "35",
                    "--fast-v-image-token-length", "576", "--fast-v-attention-rank", str(keep),
                    "--fast-v-agg-layer", "2", "--limit", str(n),
                    "--output-path", str(output / "fastv.json")]
        if repo.name == "FasterVLM":
            return [python, "-u", "experiments/m2_aokvqa.py", "--visual-token-num", str(keep),
                    "--limit", str(n), "--output-dir", str(output)]
        return [python, "-u", "experiments/m2_vispruner_aokvqa.py", "--model-path", str(MODEL),
                "--visual-token-num", str(keep), "--important-ratio", "0.5",
                "--limit", str(n), "--output-dir", str(output)]
    if repo.name == "FastV":
        return [python, "-u", "experiments/nocaps_a1_inplace_timing.py", "--model-path", str(MODEL),
                "--mode", "fastv", "--keep-tokens", str(keep), "--max-new-tokens", "64",
                "--test-size", str(n), "--output-path", str(output / "fastv.json")]
    if repo.name == "FasterVLM":
        return [python, "-u", "experiments/m3_nocaps.py", "--model-size", "13b",
                "--visual-token-num", str(keep), "--test-size", str(n), "--output-dir", str(output)]
    return [python, "-u", "experiments/m3_vispruner_nocaps.py", "--model-path", str(MODEL),
            "--visual-token-num", str(keep), "--important-ratio", "0.5",
            "--test-size", str(n), "--output-path", str(output / "vispruner.json")]


def environment(repo, uuid):
    env = dict(os.environ)
    env.update(CUDA_VISIBLE_DEVICES=uuid, PYTHONPATH=os.pathsep.join(map(str, [repo, repo / "src/LLaVA", repo / "src/transformers/src"])), PYTHONNOUSERSITE="1",
               PYTHONDONTWRITEBYTECODE="1", HF_HOME=str(URP / "hf_cache"),
               HF_HUB_OFFLINE="1", HF_DATASETS_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
               TMPDIR=str(URP / ".runtime/tmp"), TMP=str(URP / ".runtime/tmp"), TEMP=str(URP / ".runtime/tmp"),
               PIP_CACHE_DIR=str(URP / ".runtime/pip_cache"),
               OMP_NUM_THREADS="2", MKL_NUM_THREADS="2", OPENBLAS_NUM_THREADS="2")
    return env


def snapshot(uuid):
    fields = "index,uuid,memory.total,memory.used,memory.free,utilization.gpu"
    raw = subprocess.check_output(
        ["nvidia-smi", "-i", uuid, "--query-gpu=" + fields, "--format=csv,noheader,nounits"],
        text=True).strip()
    values = [v.strip() for v in raw.split(",")]
    if len(values) != 6:
        raise RuntimeError("Expected exactly one GPU: " + raw)
    processes = subprocess.check_output(
        ["nvidia-smi", "-i", uuid, "--query-compute-apps=pid,process_name,used_memory",
         "--format=csv,noheader"], text=True).strip()
    return dict(time=now(),gpu_index=int(values[0]),gpu_uuid=values[1],total_mib=int(values[2]),
                used_mib=int(values[3]),free_mib=int(values[4]),utilization=int(values[5]),
                compute_processes=processes)


def preflight(repo):
    paths = [repo / ".conda/bin/python", repo / "experiments/cuda_healthcheck.py", MODEL / "config.json", REFERENCE,
             URP / "FastV/data/aokvqa/validation", URP / "datasets/nocaps/hf_mm_eval_c65247e",
             URP / "datasets/pope/llava_pope_test.jsonl", URP / "hf_cache",
             Path(str(URP / ".runtime/tmp")), Path(str(URP / ".runtime/pip_cache"))]
    for dataset in DATASETS:
        for item in command(repo, dataset, 144, Path("/unused"), True):
            if item.startswith("experiments/") and item.endswith((".py", ".sh")):
                paths.append(repo / item)
    for path in paths:
        if not path.exists():
            raise FileNotFoundError(path)


def fingerprints(repo):
    paths = list((repo / "experiments").glob("*.py")) + list((repo / "experiments").glob("*.sh"))
    for prefix in ("", "src/LLaVA/"):
        paths += list((repo / prefix / "llava/model").glob("llava_arch.py"))
        paths += list((repo / prefix / "llava/model/multimodal_encoder").glob("clip_encoder.py"))
    paths += list((repo / "src/transformers/src/transformers/models/llama").glob("modeling_llama.py"))
    return {str(p.relative_to(repo)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(set(paths))}


def metrics(repo, dataset, keep, output, smoke):
    expected = 5 if smoke else DATASETS[dataset]
    if dataset == "pope":
        raw = output / "summary.json"
        data = read(raw)
        assert data["samples"] == expected and data["warmup_samples"] == 5
        assert data["model_size"] == "13b" and data["kept_visual_tokens"] == keep
        assert data["case"]["strategy"] == "original" and data["case"]["seed"] is None
        assert data["vision_encoder_dtype"] == "torch.float16"
        rows = [json.loads(l) for l in (output / "predictions.jsonl").read_text().splitlines()]
        questions = [json.loads(l) for l in (URP / "datasets/pope/llava_pope_test.jsonl").read_text().splitlines()]
        assert [r["question_id"] for r in rows] == [r["question_id"] for r in questions[:expected]]
        assert {r["visual_token_count"] for r in rows} == {keep}
        if smoke:
            assert data["quality"]["invalid_answers"] < expected
        else:
            assert set(data["quality"]["splits"]) == {"random", "popular", "adversarial"}
        quality, quality_metric = data["quality"]["mean_f1_x100"], "mean_F1_x100"
        extra = {key + "_f1": data["quality"]["splits"].get(key, {}).get("f1_x100")
                 for key in ("random", "popular", "adversarial")}
        timing = data
    else:
        if repo.name == "FastV":
            raw = output / "fastv.json"
        elif dataset == "nocaps" and repo.name == "VisPruner":
            raw = output / "vispruner.json"
        else:
            raw = output / "summary.json"
        data = read(raw)
        timing = data if raw.name == "summary.json" else read(raw.with_name(raw.name + ".timing.json"))
        if dataset == "aokvqa":
            if repo.name == "FastV":
                assert len(data["output"]) == len(data["labels"]) == expected
                quality = 100 * float(data["acc"])
            else:
                assert data["samples"] == expected
                assert {str(v) for v in data["reported_visual_tokens"]} == {str(keep)}
                assert data["requested_visual_tokens"] == keep
                assert "13" in data["model"]
                rows = [json.loads(l) for l in (output / "predictions.jsonl").read_text().splitlines()]
                assert [r["index"] for r in rows] == list(range(expected))
                quality = 100 * data["accuracy"]
            quality_metric = "accuracy_percent"
        else:
            assert data["sample_count"] == expected
            assert str(data["model_path"]).endswith("llava-v1.5-13b")
            if repo.name == "FasterVLM":
                assert data["kept_visual_tokens"] == keep
                rows = [json.loads(l) for l in (output / "predictions.jsonl").read_text().splitlines()]
            else:
                assert data["fastv" if repo.name == "FastV" else "vispruner"]["keep_tokens"] == keep
                rows = data["samples"]
            reference = read(REFERENCE)["samples"]
            assert [r["image_id"] for r in rows] == [r["image_id"] for r in reference[:expected]]
            assert all(row["prediction"].strip() for row in rows)
            quality, quality_metric = data["cider_x100"], "CIDEr_x100"
        extra = {}
    mean = timing.get("mean_seconds", timing.get("mean_generate_seconds"))
    median = timing.get("median_seconds", timing.get("median_generate_seconds"))
    peak = timing["max_peak_allocated_mib"]
    for value in (mean, median, peak):
        assert value is not None and math.isfinite(value) and value > 0
    if not smoke:
        assert quality is not None and math.isfinite(quality)
    return dict(experiment="M2", model="LLaVA-1.5-13B", method=repo.name, dataset=dataset,
                keep_tokens=keep, strategy="original", important_ratio=0.5 if repo.name=="VisPruner" else None,
                layer=2 if repo.name=="FastV" else None, samples=expected, warmup_samples=5,
                quality_metric=quality_metric, quality=quality, mean_seconds=mean, median_seconds=median,
                max_peak_allocated_mib=peak, shared_gpu_allowed=True,
                performance_comparison="Shared-GPU observations; quality is the primary comparison.",
                **extra, result=str(raw))


def table(path, records):
    if not records:
        return
    fields = list(dict.fromkeys(k for r in records for k in r))
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, delimiter="\t")
        writer.writeheader()
        writer.writerows(records)


def execute(args, repos, uuid, run_id, master):
    records = []
    def log(message, repo=None):
        line = now() + " " + message
        print(line, flush=True)
        destinations = {master / "run.log"}
        if repo:
            destinations.add(repo / "experiments/results" / ("m2_13b_keep144_58_" + run_id) / "run.log")
        for p in destinations:
            with p.open("a", encoding="utf-8") as f:
                f.write(line + "\n")
    def report():
        save(master / "progress.json", dict(run_id=run_id, time=now(), completed_full=len(records),
             expected_full=6*len(repos), records=records))
        table(master / "comparison.tsv", records)
    def wait_memory():
        while True:
            state = snapshot(uuid)
            if state["free_mib"] >= args.min_free_mib:
                return state
            log(f"WAIT GPU {state['gpu_index']} free={state['free_mib']} MiB; need {args.min_free_mib} MiB; retry in 30s")
            time.sleep(30)
    phases = ("smoke", "full") if args.phase == "all" else (args.phase,)
    for phase in phases:
        for dataset in DATASETS:
            for keep in BUDGETS:
                for repo in repos:
                    d = group(repo, dataset, keep)
                    out = d / ("first5" if phase=="smoke" else "round1")
                    done = out / "metrics.json"
                    if phase == "full":
                        metrics(repo, dataset, keep, d / "first5", True)
                    if done.exists():
                        checked = metrics(repo, dataset, keep, out, phase=="smoke")
                        item = read(done)
                        assert all(item[k] == v for k, v in checked.items()), "Stored metrics differ from raw output"
                        log("REUSE " + str(out), repo)
                    else:
                        for attempt in range(args.oom_retries + 1):
                            if out.exists():
                                stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
                                archived = out.with_name(out.name + ".incomplete_" + stamp)
                                out.rename(archived)
                                log("Preserved incomplete output: " + str(archived), repo)
                            state = wait_memory()
                            health_path = d / (out.name + "_cuda_health.json")
                            health_log = d / (out.name + "_cuda_health.log")
                            health_cmd = [str(repo / ".conda/bin/python"), "-u",
                                          "experiments/cuda_healthcheck.py", "--output", str(health_path)]
                            log("CUDA HEALTHCHECK " + str(out), repo)
                            with health_log.open("w", encoding="utf-8") as f:
                                health = subprocess.run(health_cmd, cwd=repo, env=environment(repo, uuid),
                                                        stdout=f, stderr=subprocess.STDOUT)
                            if health.returncode or not health_path.exists() or read(health_path)["status"] != "pass":
                                raise RuntimeError("Selected GPU failed CUDA numerical health check; "
                                                   "model evaluation was not started. See " + str(health_log))
                            state = wait_memory()
                            save(d / (out.name + "_gpu_before.json"), state)
                            log(f"START {phase} {out}; GPU free={state['free_mib']} MiB; sharing allowed", repo)
                            if dataset != "pope" and (repo.name=="FastV" or (repo.name=="VisPruner" and dataset=="nocaps")):
                                out.mkdir()
                            cmd = command(repo, dataset, keep, out, phase=="smoke")
                            log_path = d / (out.name + ".log")
                            with log_path.open("w", encoding="utf-8") as f:
                                f.write(shlex.join(cmd) + "\n")
                                f.flush()
                                result = subprocess.run(cmd, cwd=repo, env=environment(repo, uuid),
                                                        stdout=f, stderr=subprocess.STDOUT)
                            if result.returncode == 0:
                                item = metrics(repo, dataset, keep, out, phase=="smoke")
                                item.update(run_id=run_id, gpu_uuid=uuid, cuda_healthcheck="pass",
                                            cuda_health_result=str(health_path))
                                save(done, item)
                                log("DONE " + str(out), repo)
                                break
                            tail = log_path.read_text(errors="replace")[-10000:]
                            if "out of memory" not in tail.lower() or attempt == args.oom_retries:
                                raise RuntimeError(f"Evaluation failed (exit {result.returncode}): {log_path}\n{tail[-2500:]}")
                            archived_log = d / (out.name + ".oom_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f") + ".log")
                            log_path.rename(archived_log)
                            log(f"OOM; preserved {archived_log}; retry {attempt+1}/{args.oom_retries} after 30s", repo)
                            time.sleep(30)
                    if phase == "full":
                        item.update(run_id=run_id, gpu_uuid=item.get("gpu_uuid",uuid))
                        save(d / "summary.json", dict(item, rounds=1))
                        records.append(item)
                        report()
        log("PHASE COMPLETE " + phase)
    if "full" in phases:
        for repo in repos:
            own = [r for r in records if r["method"] == repo.name]
            directory = repo / "experiments/results" / ("m2_13b_keep144_58_" + run_id)
            table(directory / "method_comparison.tsv", own)
            if directory != master:
                table(directory / "comparison.tsv", own)
            save(directory / "completed.json", dict(run_id=run_id, completed_configs=len(own), expected_configs=6, time=now()))
    if "full" in phases:
        table(master / "comparison.tsv", records)
        if len(repos) > 1:
            table(master / "all_methods_comparison.tsv", records)
    save(master / ("completed_" + args.phase + ".json"),
         dict(run_id=run_id, phase=args.phase, full_runs=len(records), time=now()))
    log("ALL REQUESTED EXPERIMENTS COMPLETE")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gpu", default="0")
    parser.add_argument("--method", choices=METHODS, default=ROOT.name)
    parser.add_argument("--all-methods", action="store_true")
    parser.add_argument("--run-id")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--phase", choices=("all","smoke","full"), default="all")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--min-free-mib", type=int, default=12288)
    parser.add_argument("--oom-retries", type=int, default=2)
    args = parser.parse_args()
    if ROOT.name not in METHODS:
        parser.error("Install this script in METHOD/experiments/")
    if args.resume and not args.run_id:
        parser.error("--resume requires --run-id")
    if args.min_free_mib < 10000 or not 0 <= args.oom_retries <= 10:
        parser.error("Require at least 10000 MiB free; oom-retries must be 0..10")
    run_id = args.run_id or datetime.now(timezone(timedelta(hours=8))).strftime("%Y%m%d_%H%M%S")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", run_id):
        parser.error("Invalid --run-id")
    repos = [URP/m for m in METHODS] if args.all_methods else [URP/args.method]
    if args.dry_run:
        for phase in (("smoke","full") if args.phase=="all" else (args.phase,)):
            for dataset in DATASETS:
                for keep in BUDGETS:
                    for repo in repos:
                        out=group(repo,dataset,keep)/("first5" if phase=="smoke" else "round1")
                        print("\t".join((phase,repo.name,dataset,str(keep),shlex.join(command(repo,dataset,keep,out,phase=="smoke")))))
        return
    for repo in repos:
        preflight(repo)
    uuid = subprocess.check_output(["nvidia-smi","-i",args.gpu,"--query-gpu=uuid","--format=csv,noheader"],text=True).strip()
    if not re.fullmatch(r"GPU-[A-Za-z0-9-]+",uuid):
        parser.error("Select exactly one GPU")
    state=snapshot(uuid)
    assert args.min_free_mib < state["total_mib"]
    lock_path=Path(str(URP / ".runtime/tmp"))/("urp_m2_13b_"+uuid+".lock")
    with lock_path.open("a") as lock:
        fcntl.flock(lock.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        for repo in repos:
            provenance=dict(run_id=run_id,model="LLaVA-1.5-13B",method=repo.name,budgets=list(BUDGETS),
                            strategy="original",shared_gpu_allowed=True,sources=fingerprints(repo))
            for dataset in DATASETS:
                for keep in BUDGETS:
                    d=group(repo,dataset,keep);p=d/"run_manifest.json"
                    if p.exists():
                        if not args.resume or read(p)!=provenance:
                            raise RuntimeError("Different batch or modified scripts; refusing to overwrite: "+str(d))
                    else:
                        if d.exists() and any(d.iterdir()):
                            raise RuntimeError("Existing results without this run manifest: "+str(d))
                        d.mkdir(parents=True,exist_ok=True)
                        save(p,provenance)
            meta=repo/"experiments/results"/("m2_13b_keep144_58_"+run_id)
            meta.mkdir(parents=True,exist_ok=True)
            save(meta/("gpu_session_"+datetime.now().strftime("%Y%m%d_%H%M%S")+".json"),state)
            (meta/"git_revision.txt").write_text(subprocess.check_output(["git","rev-parse","HEAD"],cwd=repo,text=True))
        master=ROOT/"experiments/results"/("m2_13b_keep144_58_"+run_id)
        master.mkdir(parents=True,exist_ok=True)
        print(f"{now()} RUN_ID={run_id} GPU={uuid}; shared GPU allowed; min_free_mib={args.min_free_mib}",flush=True)
        print("RESULTS: "+str(master),flush=True)
        try:
            execute(args,repos,uuid,run_id,master)
        except BaseException as error:
            save(master/"last_error.json",dict(time=now(),error=repr(error)))
            raise


if __name__ == "__main__":
    main()
