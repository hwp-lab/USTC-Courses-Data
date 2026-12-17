"""Run the existing benchmark evaluator with visual pruning disabled."""
import argparse
import importlib
import json
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace

import torch
from llava.model.llava_arch import LlavaMetaForCausalLM


def main():
    repo = Path(__file__).resolve().parents[1]
    vispruner = repo.name == "VisPruner"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", choices=("aokvqa", "nocaps", "pope"))
    parser.add_argument("model_size", choices=("7b", "13b"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    if torch.cuda.device_count() != 1:
        parser.error("Expose exactly one GPU via CUDA_VISIBLE_DEVICES")

    model_path = repo.parent / "models" / f"llava-v1.5-{args.model_size}"
    limit = 5 if args.smoke else {"aokvqa": 1145, "nocaps": 1000, "pope": 8910}[args.dataset]
    output = args.output.resolve()
    opts = ["--visual-token-num", "576"]
    prefix = "m1" if args.model_size == "7b" else "m2"

    # Limit the opt-in to this evaluator process.
    LlavaMetaForCausalLM.disable_visual_pruning = True
    if args.dataset == "pope":
        from pope_eval import main as evaluate

        adapter = importlib.import_module("pope_vispruner" if vispruner else "pope_fastervlm")
        adapter.supports_unpruned_baseline = True
        baseline = SimpleNamespace(keep=576, layer=2, strategy="baseline", seed=None, important_ratio=0.5)
        adapter.smoke_cases = lambda _size: [("baseline_keep576", baseline)]
        sys.argv = [sys.argv[0], "--model-size", args.model_size, "--output-dir", str(output),
                    "--keep-tokens", "576", "--strategy", "baseline"]
        if args.smoke:
            sys.argv.append("--smoke")
        evaluate(adapter)
        summary_path = (output / "baseline_keep576" if args.smoke else output) / "summary.json"
    else:
        if args.dataset == "aokvqa":
            script = f"{prefix}_vispruner_aokvqa.py" if vispruner else f"{prefix}_aokvqa.py"
            opts += ["--limit", str(limit), "--output-dir", str(output)]
            if vispruner:
                opts += ["--model-path", str(model_path)]
            summary_path = output / "summary.json"
        elif vispruner:
            script = "m3_vispruner_nocaps.py"
            opts += ["--model-path", str(model_path), "--test-size", str(limit),
                     "--output-path", str(output / "baseline.json")]
            summary_path = output / "baseline.json.timing.json"
        else:
            script = "m3_nocaps.py"
            opts += ["--model-size", args.model_size, "--test-size", str(limit), "--output-dir", str(output)]
            summary_path = output / "summary.json"
        entry = repo / "experiments" / script
        sys.argv = [str(entry), *opts]
        runpy.run_path(str(entry), run_name="__main__")

    with summary_path.open(encoding="utf-8") as stream:
        result = json.load(stream)
    tokens = result.get("reported_visual_tokens")
    if tokens is None:
        tokens = [result.get("kept_visual_tokens", result.get("vispruner", {}).get("keep_tokens"))]
    samples = result.get("samples", result.get("sample_count"))
    if samples != limit or {str(token) for token in tokens} != {"576"}:
        raise RuntimeError(f"Unexpected sample or visual token count in {summary_path}")
    quality = result.get("cider_x100", result.get("quality", {}).get("mean_f1_x100"))
    if args.dataset == "aokvqa":
        quality = 100 * result["accuracy"]
    elif args.dataset == "nocaps" and vispruner:
        with (output / "baseline.json").open(encoding="utf-8") as stream:
            quality = json.load(stream)["cider_x100"]
    if quality is None and not args.smoke:
        raise RuntimeError(f"Score missing in {summary_path}")
    run = {
        "method": repo.name, "dataset": args.dataset, "model_size": args.model_size,
        "samples": samples, "visual_tokens": 576, "visual_pruning": False, "warmup_samples": 5,
        "quality_x100": quality,
        "mean_seconds": result.get("mean_seconds", result.get("mean_generate_seconds")),
        "median_seconds": result.get("median_seconds", result.get("median_generate_seconds")),
        "peak_allocated_mib": result["max_peak_allocated_mib"],
        "summary": str(summary_path),
    }
    with (output / "baseline_summary.json").open("x", encoding="utf-8") as stream:
        json.dump(run, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(run, flush=True)


if __name__ == "__main__":
    main()
