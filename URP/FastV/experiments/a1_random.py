"""A1 random-token control using the existing FastV timed evaluators."""
import argparse
import json
from pathlib import Path
import runpy
import sys

import torch
import llava.model.builder as builder
from a3_random_selector import install_random_selector


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", choices=("aokvqa", "nocaps"), required=True)
    parser.add_argument("--keep-tokens", choices=(288, 144, 58, 29), type=int, default=288)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--limit", type=int, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    maximum = 1145 if args.dataset == "aokvqa" else 1000
    if not 5 <= args.limit <= maximum or not 0 <= args.seed < 2**63:
        parser.error("Invalid limit or selection seed")
    root = Path(__file__).resolve().parents[1]
    if Path.cwd().resolve() != root:
        parser.error(f"Run from {root}")
    args.output_dir.mkdir(parents=True, exist_ok=False)
    report = args.output_dir / "fastv.json"
    model_path = root.parent / "models/llava-v1.5-7b"
    state = install_random_selector(args.seed)
    original_loader = builder.load_pretrained_model

    def checked_load(*positional, **options):
        loaded = original_loader(*positional, **options)
        if loaded[1].get_vision_tower().dtype != torch.float16:
            raise RuntimeError("Expected FP16 vision encoder")
        return loaded

    builder.load_pretrained_model = checked_load
    if args.dataset == "aokvqa":
        script = root / "experiments/aokvqa_full_timing.py"
        sys.argv = [str(script), "--model-path", str(model_path), "--output-path", str(report),
                    "--use-fast-v", "--fast-v-inplace", "--fast-v-sys-length", "35",
                    "--fast-v-image-token-length", "576", "--fast-v-attention-rank", str(args.keep_tokens),
                    "--fast-v-agg-layer", "2", "--limit", str(args.limit)]
    else:
        script = root / "experiments/nocaps_a1_inplace_timing.py"
        sys.argv = [str(script), "--model-path", str(model_path), "--output-path", str(report),
                    "--mode", "fastv", "--keep-tokens", str(args.keep_tokens),
                    "--max-new-tokens", "64", "--test-size", str(args.limit)]
    try:
        runpy.run_path(str(script), run_name="__main__")
    finally:
        builder.load_pretrained_model = original_loader
    # NoCaps has multiple decode steps without KV cache, so its selector can run
    # more than once per image. Preserve that existing FastV behavior.
    expected = args.limit + 5
    if state["calls"] < expected or (args.dataset == "aokvqa" and state["calls"] != expected):
        raise RuntimeError(f"Unexpected random-selection call count: {state['calls']}")
    metadata = {
        "experiment": "A1", "method": "FastV", "dataset": args.dataset,
        "strategy": "random", "seed": args.seed, "retained_tokens": args.keep_tokens,
        "candidate_tokens": 576, "layer": 2, "warmup_samples": 5,
        "measured_samples": args.limit, "vision_encoder_dtype": "torch.float16",
        "dataset_seed": 45 if args.dataset == "nocaps" else None,
        "use_cache": False, "selection_calls": state["calls"],
        "first_selected_indices": state["first_indices"], "status": "complete",
        "selection_note": "Original no-KV-cache behavior; selection may repeat during decoding.",
    }
    (args.output_dir / "a1_metadata.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
