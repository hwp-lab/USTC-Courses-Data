"""Evaluate FasterVLM on the exact FastV M3 NoCaps subset."""
import argparse
import io
import json
import os
import statistics
import subprocess
import time
from importlib.metadata import version
from pathlib import Path
from types import SimpleNamespace

import pyarrow.parquet as pq
import torch
from PIL import Image
from tqdm import tqdm

from llava.constants import DEFAULT_IMAGE_TOKEN, DEFAULT_IM_END_TOKEN, DEFAULT_IM_START_TOKEN, IMAGE_TOKEN_INDEX
from llava.conversation import SeparatorStyle, conv_templates
from llava.mm_utils import process_images, tokenizer_image_token
from llava.model.builder import load_pretrained_model
from llava.utils import disable_torch_init


ROOT = Path(__file__).resolve().parents[2]
FASTV_ROOT = ROOT / "FastV"
DATA_DIR = ROOT / "datasets/nocaps/hf_mm_eval_c65247e"
FASTV_REPORT = FASTV_ROOT / "../.runtime/nocaps_reference.json"
PROMPT = "Describe the image in one sentence."
SAMPLE_COUNT = 1000
WARMUP = 5
MAX_NEW_TOKENS = 64


def load_samples(limit, reference_report=FASTV_REPORT):
    historical = json.loads(reference_report.read_text(encoding="utf-8"))
    samples = historical["samples"]
    if (historical["seed"], historical["prompt"], historical["max_new_tokens"]) != (
        45, PROMPT, MAX_NEW_TOKENS
    ):
        raise ValueError("FastV report settings differ from the M3 protocol")
    if len(samples) != SAMPLE_COUNT or len({row["image_id"] for row in samples}) != SAMPLE_COUNT:
        raise ValueError("Expected 1000 distinct image IDs in the FastV report")

    expected = {row["image_id"]: row for row in samples[:limit]}
    by_id = {}
    for shard in sorted(DATA_DIR.glob("validation-*.parquet")):
        columns = ["id", "image_open_images_id", "media", "answer"]
        for batch in pq.ParquetFile(shard).iter_batches(batch_size=16, columns=columns):
            for row in batch.to_pylist():
                image_id = row["id"]
                if image_id not in expected:
                    continue
                reference = expected[image_id]
                if (
                    image_id in by_id
                    or len(row["media"]) != 1
                    or len(row["answer"]) != 10
                    or row["image_open_images_id"] != reference["open_images_id"]
                    or row["answer"] != reference["references"]
                ):
                    raise ValueError(f"Data differs from FastV M3 for image {image_id}")
                by_id[image_id] = row
            if len(by_id) == limit:
                return [by_id[image_id] for image_id in expected]
    raise ValueError(f"Found {len(by_id)}/{limit} selected NoCaps images in {DATA_DIR}")


def score_captions(output_dir):
    # FastV's environment already has the same PTBTokenizer and CIDEr scorer.
    command = """
import json
import sys
from pathlib import Path
from nocaps_first5 import score_captions

root = Path(sys.argv[1])
with (root / "predictions.jsonl").open(encoding="utf-8") as stream:
    samples = [json.loads(line) for line in stream]
score = score_captions(samples)
with (root / "cider.json").open("x", encoding="utf-8") as stream:
    json.dump({"cider": score, "cider_x100": score * 100, "samples": samples},
              stream, ensure_ascii=False, indent=2)
"""
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(str(FASTV_ROOT / path) for path in (
        "experiments", "src/LLaVA", "src/transformers/src"
    ))
    env["CUDA_VISIBLE_DEVICES"] = ""
    subprocess.run(
        [str(FASTV_ROOT / ".conda/bin/python"), "-c", command, str(output_dir)],
        cwd=FASTV_ROOT, env=env, check=True,
    )
    return json.loads((output_dir / "cider.json").read_text(encoding="utf-8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-size", choices=("7b", "13b"), default="7b")
    parser.add_argument("--visual-token-num", type=int, default=288)
    parser.add_argument("--test-size", type=int, default=SAMPLE_COUNT)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    if not WARMUP <= args.test_size <= SAMPLE_COUNT:
        parser.error("--test-size must be between 5 and 1000")
    if not 1 <= args.visual_token_num <= 576:
        parser.error("--visual-token-num must be between 1 and 576")

    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=False)
    model_path = ROOT / f"models/llava-v1.5-{args.model_size}"
    reference_report = FASTV_REPORT
    if args.model_size == "13b":
        reference_report = FASTV_ROOT / "../.runtime/nocaps_reference.json"
    rows = load_samples(args.test_size, reference_report)
    disable_torch_init()
    tokenizer, model, processor, _ = load_pretrained_model(
        str(model_path), None, model_path.name, load_4bit=True,
        visual_token_num=args.visual_token_num,
    )
    model.eval()
    vision_dtype = model.get_vision_tower().dtype
    if vision_dtype != torch.float16:
        raise RuntimeError(f"Expected FP16 vision encoder, got {vision_dtype}")
    print(f"Vision encoder dtype: {vision_dtype}", flush=True)

    marker = DEFAULT_IMAGE_TOKEN
    if model.config.mm_use_im_start_end:
        marker = DEFAULT_IM_START_TOKEN + marker + DEFAULT_IM_END_TOKEN
    conversation = conv_templates["llava_v1"].copy()
    conversation.append_message(conversation.roles[0], marker + "\n" + PROMPT)
    conversation.append_message(conversation.roles[1], None)
    input_ids = tokenizer_image_token(
        conversation.get_prompt(), tokenizer, IMAGE_TOKEN_INDEX, return_tensors="pt"
    ).unsqueeze(0).to(model.device)
    image_start, = (input_ids[0] == IMAGE_TOKEN_INDEX).nonzero(as_tuple=True)[0].tolist()
    image_count = model.get_vision_tower().num_patches
    if image_count != 576:
        raise ValueError(f"Expected 576 image tokens before pruning, got {image_count}")
    stop = conversation.sep2 if conversation.sep_style == SeparatorStyle.TWO else conversation.sep
    if stop != tokenizer.eos_token:
        raise ValueError(f"Expected the conversation separator to match EOS, got {stop!r}")
    image_args = SimpleNamespace(image_aspect_ratio="pad")

    def predict(sample, measure):
        with Image.open(io.BytesIO(sample["media"][0]["bytes"])) as image:
            image_size = image.size
            tensor = process_images([image.convert("RGB")], processor, image_args)
        tensor = tensor.to(model.device, dtype=torch.float16)

        with torch.inference_mode():
            if measure:
                torch.cuda.synchronize(model.device)
                torch.cuda.reset_peak_memory_stats(model.device)
                start = time.perf_counter()
            output, kept, _ = model.generate(
                input_ids, images=tensor, image_sizes=[image_size], do_sample=False,
                use_cache=True, max_new_tokens=MAX_NEW_TOKENS,
                eos_token_id=tokenizer.eos_token_id, output_attentions=False,
                output_scores=False, return_dict_in_generate=False,
            )
            if measure:
                torch.cuda.synchronize(model.device)
                elapsed = time.perf_counter() - start
                peak = torch.cuda.max_memory_allocated(model.device) / 1024**2

        if kept != args.visual_token_num:
            raise RuntimeError(f"Expected {args.visual_token_num} visual tokens, got {kept}")
        # FasterVLM passes input embeddings to generate, so output contains
        # generated IDs without the textual prompt.
        generated = output[0]
        text = tokenizer.decode(generated, skip_special_tokens=True).strip()
        if text.endswith(stop):
            text = text[:-len(stop)].strip()
        if not text:
            raise RuntimeError(f"Empty caption for image {sample['id']}")
        if not measure:
            return None
        return {
            "image_id": sample["id"], "open_images_id": sample["image_open_images_id"],
            "prediction": text, "references": sample["answer"],
            "visual_token_num": kept,
            "generated_tokens": generated.numel(),
            "generate_seconds": elapsed, "peak_allocated_mib": peak,
        }

    settings = {
        "experiment": "M3" if args.model_size == "7b" else "M4", "method": "FasterVLM", "model_path": str(model_path),
        "dataset": "NoCaps validation", "seed": 45, "sample_count": len(rows),
        "reference_run": str(reference_report), "prompt": PROMPT,
        "vision_encoder_dtype": str(vision_dtype),
        "load_4bit": True, "use_cache": True, "do_sample": False,
        "max_new_tokens": MAX_NEW_TOKENS, "warmup_samples": WARMUP,
        "image_token_start": image_start, "image_token_count": image_count,
        "kept_visual_tokens": args.visual_token_num,
        "gpu": torch.cuda.get_device_name(model.device),
        "cuda_visible_devices": os.environ.get("CUDA_VISIBLE_DEVICES"),
        "llm_attention_class": type(model.model.layers[0].self_attn).__name__,
        "versions": {name: version(name) for name in ("torch", "transformers", "bitsandbytes")},
    }
    print(json.dumps(settings, ensure_ascii=False), flush=True)

    print(f"Warmup: {WARMUP} selected images", flush=True)
    for row in rows[:WARMUP]:
        predict(row, False)

    results = []
    with (output_dir / "predictions.jsonl").open("x", encoding="utf-8") as stream:
        for row in tqdm(rows, desc="FasterVLM NoCaps", unit="image"):
            record = predict(row, True)
            stream.write(json.dumps(record, ensure_ascii=False) + "\n")
            stream.flush()
            results.append(record)

    summary = {
        **settings,
        "mean_seconds": statistics.mean(row["generate_seconds"] for row in results),
        "median_seconds": statistics.median(row["generate_seconds"] for row in results),
        "max_peak_allocated_mib": max(row["peak_allocated_mib"] for row in results),
        "mean_generated_tokens": statistics.mean(row["generated_tokens"] for row in results),
        "timing_scope": "CUDA-synchronized generation including image encoding and pruning; excludes loading, preprocessing, tokenization and CIDEr",
    }
    scores = score_captions(output_dir)
    summary.update(cider=scores["cider"], cider_x100=scores["cider_x100"])
    with (output_dir / "summary.json").open("x", encoding="utf-8") as stream:
        json.dump(summary, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
