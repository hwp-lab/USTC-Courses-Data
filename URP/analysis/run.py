"""Expand archived configurations into original method-specific CLI calls."""
import argparse
import json
import os
from pathlib import Path
import shlex
import subprocess

ROOT = Path(__file__).resolve().parents[1]
METHODS = ("FastV", "FasterVLM", "VisPruner")
LIMIT = {"aokvqa": 1145, "nocaps": 1000, "pope": 8910}


def command(repo, cfg, out):
    method = repo.name
    fast, vis = method == "FastV", method == "VisPruner"
    task, size, keep = cfg["dataset"], cfg["model"], str(cfg["keep"])
    model = str(ROOT / "models" / ("llava-v1.5-" + size))
    stage = cfg["case"].split("-")[0]
    layer, ratio = str(cfg.get("layer", 2)), str(cfg.get("important_ratio", 0.5))
    seed = [] if cfg["seed"] is None else ["--seed", str(cfg["seed"])]
    dest = ["--output-dir", str(out)]
    filename = ["--output-path", str(out / ("fastv.json" if fast else "vispruner.json"))]
    weights = ["--model-path", model]
    if cfg["strategy"] == "baseline" and not fast:
        return ["run_unpruned_baseline.py", task, size, str(out)]
    if task == "pope":
        return [f"pope_{method.lower()}.py", "--model-size", size, "--keep-tokens", keep,
                "--strategy", cfg["strategy"], "--layer", layer, "--important-ratio", ratio, *seed, *dest]
    if stage == "A1":
        # The original 288-token jobs predate the renaming of A3 to A1.
        if keep == "288":
            if fast and task == "aokvqa":
                return ["a3_aokvqa.py", "--subset", "full", *weights, *seed, *filename]
            if fast:
                return ["nocaps_a3_random.py", *weights, *seed, *filename]
            name = "a3_vispruner_random.py" if vis else "a3_random.py"
            return [name, "--dataset" if vis else "--task", task,
                    "--limit", str(LIMIT[task]), *seed, *dest]
        return ["a1_random.py", "--dataset", task, "--keep-tokens", keep,
                "--limit", str(LIMIT[task]), *seed, *dest]
    if fast:
        if task == "aokvqa":
            args = ["aokvqa_full_timing.py", *weights, *filename, "--limit", "1145"]
            if keep != "576":
                args += ["--use-fast-v", "--fast-v-inplace", "--fast-v-sys-length", "35",
                         "--fast-v-image-token-length", "576", "--fast-v-attention-rank", keep,
                         "--fast-v-agg-layer", layer]
            return args
        args = ["--mode", "baseline" if keep == "576" else "fastv", "--keep-tokens", keep]
        if stage == "A2":
            return ["nocaps_a2_inplace_timing.py", "--fastv-layer", layer, *weights, *args, *filename]
        return ["nocaps_a1_inplace_timing.py", *weights, *args, *filename]
    options = ["--visual-token-num", keep]
    if vis:
        options += [*weights, "--important-ratio", ratio]
    if task == "aokvqa":
        prefix = "m1" if size == "7b" else "m2"
        return [prefix + ("_vispruner" if vis else "") + "_aokvqa.py", *options, "--limit", str(LIMIT[task]), *dest]
    if vis:
        return ["m3_vispruner_nocaps.py", *options, *filename]
    return ["m3_nocaps.py", "--model-size", size, *options, *dest]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("method", choices=METHODS)
    parser.add_argument("stage", choices=("M1", "M2", "A1", "A2", "A3", "A4"))
    parser.add_argument("--dataset", choices=LIMIT)
    parser.add_argument("--keep", type=int)
    parser.add_argument("--case", help="Exact case string from runs.json")
    parser.add_argument("--run", help="round1, seed1, ...")
    parser.add_argument("--execute", action="store_true", help="Run the printed commands (requires GPU)")
    args = parser.parse_args()
    repo = ROOT / args.method
    plan = repo / "experiments" / args.stage / "runs.json"
    if not plan.is_file():
        parser.error(f"{args.method} has no {args.stage} runs")
    rows = [row for row in json.loads(plan.read_text()) if all(
        getattr(args, k) in (None, row[k]) for k in ("dataset", "keep", "case", "run"))]
    if not rows:
        parser.error("No matching run")
    for row in rows:
        out = ROOT / "runs" / args.method / args.stage / row["case"] / row["run"]
        name, *options = command(repo, row, out)
        script = repo / "experiments" / name
        if not script.is_file():
            raise FileNotFoundError(script)
        cmd = [str(repo / ".conda/bin/python"), "-u", str(script), *options]
        print(shlex.join(cmd), flush=True)
        if not args.execute:
            continue
        if out.exists():
            raise FileExistsError(f"Choose another run or archive your previous output: {out}")
        if "--output-path" in options:
            out.mkdir(parents=True)
        env = os.environ.copy()
        env.setdefault("CUDA_VISIBLE_DEVICES", "0")
        env.update(PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1",
                   PYTHONPATH=os.pathsep.join(map(str, [repo, repo/"src/LLaVA", repo/"src/transformers/src"])),
                   HF_HOME=str(ROOT / "hf_cache"), HF_HUB_OFFLINE="1",
                   TRANSFORMERS_OFFLINE="1", HF_DATASETS_OFFLINE="1")
        subprocess.run(cmd, cwd=repo, env=env, check=True)


if __name__ == "__main__":
    main()
