"""Run the A1 random-token control with the existing FasterVLM evaluators."""
import argparse
import hashlib
import json
from pathlib import Path
import runpy
import sys

import torch
from llava.model.llava_arch import LlavaMetaForCausalLM


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", required=True, choices=("aokvqa", "nocaps"))
    parser.add_argument("--seed", required=True, type=int)
    parser.add_argument("--limit", required=True, type=int)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--keep-tokens", type=int, choices=(288, 144, 58, 29), default=288)
    args = parser.parse_args()
    if not 0 <= args.seed < 2**63:
        parser.error("--seed must be 0..2**63-1")

    maximum = 1145 if args.dataset == "aokvqa" else 1000
    if not 5 <= args.limit <= maximum:
        parser.error(f"--limit must be between 5 and {maximum}")
    output = args.output_dir.resolve()
    if output.exists():
        parser.error(f"Output already exists: {output}")

    root = Path(__file__).resolve().parents[1]
    generator = torch.Generator(device="cpu").manual_seed(args.seed)
    selection_digest = hashlib.sha256()
    state = {"calls": 0, "first_selected_indices": None, "first_measured_indices": None}
    original_encode = LlavaMetaForCausalLM.encode_images

    def encode_random(model, images):
        image_features, image_attentions = model.get_model().get_vision_tower()(images)
        batch, count, _ = image_features.shape
        keep = model.get_visual_token_num()
        if batch != 1 or count != 576 or keep != args.keep_tokens:
            raise ValueError(f"Expected one image and {args.keep_tokens}/576 tokens, got {batch}, {keep}/{count}")

        indices = torch.randperm(count, generator=generator)[:keep]
        sorted_indices = sorted(indices.tolist())
        selection_digest.update(json.dumps(sorted_indices).encode("ascii") + b"\n")
        state["calls"] += 1
        if state["calls"] == 1:
            state["first_selected_indices"] = sorted_indices
        if state["calls"] == 6:
            state["first_measured_indices"] = sorted_indices

        mask = torch.zeros(batch, count, dtype=torch.bool, device=image_features.device)
        mask.scatter_(1, indices.to(image_features.device).unsqueeze(0), True)
        projected = model.get_model().mm_projector(image_features)
        return projected, mask, image_attentions.mean(dim=1)

    LlavaMetaForCausalLM.encode_images = encode_random
    script = root / "experiments" / ("m1_aokvqa.py" if args.dataset == "aokvqa" else "m3_nocaps.py")
    if args.dataset == "aokvqa":
        sys.argv = [str(script), "--visual-token-num", str(args.keep_tokens), "--limit", str(args.limit),
                    "--output-dir", str(output)]
    else:
        sys.argv = [str(script), "--model-size", "7b", "--visual-token-num", str(args.keep_tokens),
                    "--test-size", str(args.limit), "--output-dir", str(output)]

    try:
        runpy.run_path(str(script), run_name="__main__")
    finally:
        LlavaMetaForCausalLM.encode_images = original_encode

    summary_path = output / "summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    summary.update(experiment="A1", selection_strategy="uniform_random", selection_seed=args.seed)
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    expected_calls = 5 + args.limit
    if state["calls"] != expected_calls:
        raise RuntimeError(f"Expected {expected_calls} selections, got {state['calls']}")
    state.update({
        "experiment": "A1", "strategy": "random",
        "task": args.dataset, "seed": args.seed,
        "retain_tokens": args.keep_tokens, "candidate_tokens": 576,
        "warmup_samples": 5, "measured_samples": args.limit,
        "selection_sha256": selection_digest.hexdigest(),
        "rng": "torch.Generator CPU; randperm without replacement",
        "selection_position": "after vision encoder, before LLM",
    })
    with (output / "a1_metadata.json").open("x", encoding="utf-8") as stream:
        json.dump(state, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(f"A1 selection metadata: {output / 'a1_metadata.json'}", flush=True)


if __name__ == "__main__":
    main()
