"""Run the M3 NoCaps captioning and CIDEr smoke test on five images."""

import argparse
import io
import json
from pathlib import Path
from types import SimpleNamespace

import pyarrow.parquet as pq
import torch
from PIL import Image
from llava.constants import (
    DEFAULT_IMAGE_TOKEN,
    DEFAULT_IM_END_TOKEN,
    DEFAULT_IM_START_TOKEN,
    IMAGE_TOKEN_INDEX,
)
from llava.conversation import SeparatorStyle, conv_templates
from llava.mm_utils import KeywordsStoppingCriteria, get_model_name_from_path
from llava.mm_utils import process_images, tokenizer_image_token
from llava.model.builder import load_pretrained_model
from llava.utils import disable_torch_init
from pycocoevalcap.cider.cider import Cider
from pycocoevalcap.tokenizer.ptbtokenizer import PTBTokenizer

PROMPT = "Describe the image in one sentence."
SAMPLE_COUNT = 5
MAX_NEW_TOKENS = 64
FASTV_LAYER = 2
IMAGE_TOKEN_COUNT = 576
FASTV_KEEP = 288
DATA_DIR = Path(__file__).resolve().parents[2] / "datasets/nocaps/hf_mm_eval_c65247e"
MODEL_DIR = Path(__file__).resolve().parents[2] / "models/llava-v1.5-7b"


def load_samples(data_dir):
    """Take the first five rows in shard order, with the original image IDs."""
    samples = []
    for shard in sorted(data_dir.glob("validation-*.parquet")):
        columns = ["id", "image_open_images_id", "media", "answer"]
        for batch in pq.ParquetFile(shard).iter_batches(batch_size=SAMPLE_COUNT, columns=columns):
            for row in batch.to_pylist():
                if len(row["media"]) != 1 or len(row["answer"]) != 10:
                    raise ValueError(f"Unexpected image or reference count for ID {row['id']}")
                samples.append(row)
                if len(samples) == SAMPLE_COUNT:
                    if len({row["id"] for row in samples}) != SAMPLE_COUNT:
                        raise ValueError("Duplicate image IDs in the sample")
                    return samples
    raise ValueError(f"Expected at least {SAMPLE_COUNT} NoCaps rows in {data_dir}")


def score_captions(results):
    """Pair one prediction and ten references per ID, then score the whole sample."""
    references = {
        row["image_id"]: [{"caption": caption} for caption in row["references"]]
        for row in results
    }
    predictions = {row["image_id"]: [{"caption": row["prediction"]}] for row in results}
    tokenizer = PTBTokenizer()
    score, image_scores = Cider().compute_score(
        tokenizer.tokenize(references), tokenizer.tokenize(predictions)
    )
    for row, image_score in zip(results, image_scores):
        row["cider"] = float(image_score)
    return float(score)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=DATA_DIR)
    parser.add_argument("--model-path", type=Path, default=MODEL_DIR)
    parser.add_argument("--use-fast-v", action="store_true", help="Use FastV token masking at K=2, R=50%")
    parser.add_argument("--output-path", type=Path, required=True)
    args = parser.parse_args()
    if args.output_path.exists():
        parser.error(f"Output already exists: {args.output_path}")

    samples = load_samples(args.data_dir)
    disable_torch_init()
    model_path = str(args.model_path)
    tokenizer, model, image_processor, _ = load_pretrained_model(
        model_path, None, get_model_name_from_path(model_path), load_4bit=True, device="cuda"
    )
    model.eval()

    image_token = DEFAULT_IMAGE_TOKEN
    if model.config.mm_use_im_start_end:
        image_token = DEFAULT_IM_START_TOKEN + image_token + DEFAULT_IM_END_TOKEN
    conv = conv_templates["llava_v1"].copy()
    conv.append_message(conv.roles[0], image_token + "\n" + PROMPT)
    conv.append_message(conv.roles[1], None)
    input_ids = tokenizer_image_token(
        conv.get_prompt(), tokenizer, IMAGE_TOKEN_INDEX, return_tensors="pt"
    ).unsqueeze(0).to(model.device)
    image_positions = (input_ids[0] == IMAGE_TOKEN_INDEX).nonzero(as_tuple=True)[0]
    if image_positions.numel() != 1:
        raise ValueError("Expected exactly one image placeholder in the prompt")
    image_start = image_positions.item()
    stop = conv.sep2 if conv.sep_style == SeparatorStyle.TWO else conv.sep

    # Derive the image start from the actual prompt instead of copying A-OKVQA's value.
    model.config.use_fast_v = args.use_fast_v
    if args.use_fast_v:
        model.config.fast_v_inplace = False
        model.config.fast_v_sys_length = image_start
        model.config.fast_v_image_token_length = IMAGE_TOKEN_COUNT
        model.config.fast_v_attention_rank = FASTV_KEEP
        model.config.fast_v_agg_layer = FASTV_LAYER
    model.model.reset_fastv()

    results = []
    image_args = SimpleNamespace(image_aspect_ratio="pad")
    with torch.inference_mode():
        for sample in samples:
            with Image.open(io.BytesIO(sample["media"][0]["bytes"])) as image:
                image_tensor = process_images([image.convert("RGB")], image_processor, image_args)
            image_tensor = image_tensor.to(model.device, dtype=torch.float16)
            output_ids = model.generate(
                input_ids,
                images=image_tensor,
                do_sample=False,
                max_new_tokens=MAX_NEW_TOKENS,
                use_cache=False,
                output_attentions=args.use_fast_v,
                stopping_criteria=[KeywordsStoppingCriteria([stop], tokenizer, input_ids)],
            )
            prediction = tokenizer.decode(
                output_ids[0, input_ids.shape[1]:], skip_special_tokens=True
            ).strip()
            if prediction.endswith(stop):
                prediction = prediction[:-len(stop)].strip()
            if not prediction:
                raise RuntimeError(f"Empty caption for image {sample['id']}")
            print(f"[{len(results) + 1}/{SAMPLE_COUNT}] ID {sample['id']}: {prediction}", flush=True)
            results.append({
                "image_id": sample["id"],
                "open_images_id": sample["image_open_images_id"],
                "prediction": prediction,
                "references": sample["answer"],
            })

    score = score_captions(results)
    report = {
        "experiment": "M3 NoCaps smoke test",
        "mode": "fastv_mask" if args.use_fast_v else "baseline",
        "model_path": model_path,
        "load_4bit": True,
        "data_dir": str(args.data_dir),
        "split": "validation",
        "sample_count": len(results),
        "prompt": PROMPT,
        "max_new_tokens": MAX_NEW_TOKENS,
        "image_token_start": image_start,
        "fastv": {"layer": FASTV_LAYER, "image_tokens": IMAGE_TOKEN_COUNT, "keep_tokens": FASTV_KEEP}
        if args.use_fast_v else None,
        "cider": score,
        "cider_x100": score * 100,
        "samples": results,
    }
    args.output_path.parent.mkdir(parents=True, exist_ok=True)
    with args.output_path.open("x", encoding="utf-8") as output:
        json.dump(report, output, ensure_ascii=False, indent=2)
        output.write("\n")
    print(f"CIDEr: {score:.4f} (x100: {score * 100:.2f})")
    print(f"Results saved to {args.output_path}")


if __name__ == "__main__":
    main()
