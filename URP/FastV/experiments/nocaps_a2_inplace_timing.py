"""NoCaps seed-45 subset quality and M1-style generation timing."""
import argparse
import io
import json
import statistics
import time
from pathlib import Path
from types import SimpleNamespace

import pyarrow.parquet as pq
import torch
from PIL import Image
from tqdm import tqdm
from llava.constants import DEFAULT_IMAGE_TOKEN, DEFAULT_IM_END_TOKEN, DEFAULT_IM_START_TOKEN, IMAGE_TOKEN_INDEX
from llava.conversation import SeparatorStyle, conv_templates
from llava.mm_utils import KeywordsStoppingCriteria, get_model_name_from_path, process_images, tokenizer_image_token
from llava.model.builder import load_pretrained_model
from llava.utils import disable_torch_init

from nocaps_first5 import DATA_DIR, PROMPT, score_captions
from nocaps_seed45_1000 import SAMPLE_COUNT, select_image_ids


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-path", required=True)
    parser.add_argument("--mode", choices=("baseline", "fastv"), required=True)
    parser.add_argument("--output-path", type=Path, required=True)
    parser.add_argument("--max-new-tokens", type=int, default=64)
    parser.add_argument("--test-size", type=int, help="Run only the first N sampled images for a smoke test")
    parser.add_argument("--keep-tokens", type=int, default=288, help="Number of image tokens to keep (1-576)")
    parser.add_argument("--fastv-layer", type=int, default=2, choices=range(1, 32), help="FastV pruning layer K (1-31 for LLaVA-1.5-7B)")
    args = parser.parse_args()
    if not 1 <= args.keep_tokens <= 576:
        parser.error("keep-tokens must be between 1 and 576")
    if args.max_new_tokens < 1 or (args.test_size is not None and not 5 <= args.test_size <= SAMPLE_COUNT):
        parser.error("max-new-tokens must be positive; test-size must be between 5 and 1000")
    output_path = args.output_path
    timing_path = Path(str(output_path) + ".timing.json")
    if output_path.exists() or timing_path.exists():
        parser.error("Output exists. Choose a new output path.")
    selected = select_image_ids()
    rows = []
    for shard in sorted(DATA_DIR.glob("validation-*.parquet")):
        parquet = pq.ParquetFile(shard)
        for batch in parquet.iter_batches(batch_size=16, columns=["id", "image_open_images_id", "media", "answer"]):
            for sample in batch.to_pylist():
                if sample["id"] in selected:
                    rows.append(sample)
    if len(rows) != SAMPLE_COUNT or len({row["id"] for row in rows}) != SAMPLE_COUNT:
        raise ValueError("Selected images are missing or duplicated")
    if args.test_size is not None:
        rows = rows[:args.test_size]

    disable_torch_init()
    tokenizer, model, processor, _ = load_pretrained_model(
        args.model_path, None, get_model_name_from_path(args.model_path),
        load_4bit=True, device="cuda"
    )
    model.eval()
    image_marker = DEFAULT_IMAGE_TOKEN
    if model.config.mm_use_im_start_end:
        image_marker = DEFAULT_IM_START_TOKEN + image_marker + DEFAULT_IM_END_TOKEN
    conv = conv_templates["llava_v1"].copy()
    conv.append_message(conv.roles[0], image_marker + "\n" + PROMPT)
    conv.append_message(conv.roles[1], None)
    input_ids = tokenizer_image_token(
        conv.get_prompt(), tokenizer, IMAGE_TOKEN_INDEX, return_tensors="pt"
    ).unsqueeze(0).to(model.device)
    positions = (input_ids[0] == IMAGE_TOKEN_INDEX).nonzero(as_tuple=True)[0]
    if positions.numel() != 1:
        raise ValueError("Expected exactly one image placeholder")
    image_start = positions.item()
    image_count = model.get_vision_tower().num_patches
    if image_count != 576:
        raise ValueError(f"Expected 576 image tokens, got {image_count}")
    stop = conv.sep2 if conv.sep_style == SeparatorStyle.TWO else conv.sep

    model.config.use_fast_v = args.mode == "fastv"
    if args.mode == "fastv":
        model.config.fast_v_inplace = True
        model.config.fast_v_sys_length = image_start
        model.config.fast_v_image_token_length = image_count
        model.config.fast_v_attention_rank = args.keep_tokens
        model.config.fast_v_agg_layer = args.fastv_layer
    model.model.reset_fastv()
    image_args = SimpleNamespace(image_aspect_ratio="pad")

    def infer(sample, measure):
        with Image.open(io.BytesIO(sample["media"][0]["bytes"])) as image:
            tensor = process_images([image.convert("RGB")], processor, image_args)
        tensor = tensor.to(model.device, dtype=torch.float16)
        stopping = KeywordsStoppingCriteria([stop], tokenizer, input_ids)
        if measure:
            torch.cuda.synchronize()
            torch.cuda.reset_peak_memory_stats()
            start = time.perf_counter()
        with torch.inference_mode():
            output = model.generate(
                input_ids, images=tensor, attention_mask=None, do_sample=False,
                max_new_tokens=args.max_new_tokens, use_cache=False,
                output_attentions=(args.mode == "fastv"),
                return_dict_in_generate=False, stopping_criteria=[stopping],
            )
        measurement = None
        if measure:
            torch.cuda.synchronize()
            measurement = {
                "image_id": sample["id"],
                "generate_seconds": time.perf_counter() - start,
                "peak_allocated_mib": torch.cuda.max_memory_allocated() / 1024**2,
            }
        text = tokenizer.decode(
            output[0, input_ids.shape[1]:], skip_special_tokens=True
        ).strip()
        if text.endswith(stop):
            text = text[:-len(stop)].strip()
        if not text:
            raise RuntimeError(f"Empty caption for {sample['id']}")
        return text, measurement

    print("Warmup: first 5 selected images", flush=True)
    for row in rows[:5]:
        infer(row, False)

    results, measurements = [], []
    for row in tqdm(rows, desc=args.mode, unit="image"):
        caption, measurement = infer(row, True)
        results.append({
            "image_id": row["id"], "open_images_id": row["image_open_images_id"],
            "prediction": caption, "references": row["answer"],
        })
        measurements.append(measurement)

    score = score_captions(results)
    times = [x["generate_seconds"] for x in measurements]
    peaks = [x["peak_allocated_mib"] for x in measurements]
    settings = {
        "mode": args.mode, "fastv_inplace": args.mode == "fastv",
        "model_path": str(Path(args.model_path).resolve()), "seed": 45,
        "sample_count": len(rows), "subset": "seed45_1000" if args.test_size is None else "smoke_test",
        "prompt": PROMPT, "max_new_tokens": args.max_new_tokens,
        "load_4bit": True, "use_cache": False, "do_sample": False,
        "output_attentions": args.mode == "fastv", "return_dict_in_generate": False,
        "image_token_start": image_start,
        "image_token_count": image_count,
        "fastv": {"layer": args.fastv_layer, "keep_tokens": args.keep_tokens} if args.mode == "fastv" else None,
        "gpu": torch.cuda.get_device_name(0),
    }
    report = {**settings, "cider": score, "cider_x100": score * 100, "samples": results}
    timing = {
        **settings, "warmup_samples": 5, "measured_samples": len(measurements),
        "timing_scope": "CUDA-synchronized model.generate, includes image encoder; excludes preprocessing, loading and tokenization",
        "mean_seconds": statistics.mean(times), "median_seconds": statistics.median(times),
        "min_seconds": min(times), "max_seconds": max(times),
        "max_peak_allocated_mib": max(peaks), "measurements": measurements,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("x", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
        f.write("\n")
    with timing_path.open("x", encoding="utf-8") as f:
        json.dump(timing, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"CIDEr={score * 100:.2f}, mean={timing['mean_seconds']:.4f}s, peak={timing['max_peak_allocated_mib']:.2f} MiB")
    print(f"Results: {output_path} and {timing_path}")


if __name__ == "__main__":
    main()
