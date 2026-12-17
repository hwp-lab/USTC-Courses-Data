"""Generate and score NoCaps validation captions, with resumable predictions."""

import argparse
import fcntl
import io
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pyarrow.parquet as pq
import torch
from PIL import Image
from llava.constants import DEFAULT_IMAGE_TOKEN, DEFAULT_IM_END_TOKEN, DEFAULT_IM_START_TOKEN, IMAGE_TOKEN_INDEX
from llava.conversation import SeparatorStyle, conv_templates
from llava.mm_utils import KeywordsStoppingCriteria, get_model_name_from_path, process_images, tokenizer_image_token
from llava.model.builder import load_pretrained_model
from llava.utils import disable_torch_init
from tqdm import tqdm

from nocaps_first5 import DATA_DIR, FASTV_KEEP, FASTV_LAYER, IMAGE_TOKEN_COUNT
from nocaps_first5 import MAX_NEW_TOKENS, PROMPT, score_captions

VALIDATION_SIZE = 4500


def iter_rows(shards, columns, limit):
    remaining = limit
    for shard in shards:
        for batch in pq.ParquetFile(shard).iter_batches(batch_size=16, columns=columns):
            rows = batch.slice(0, remaining).to_pylist()
            yield from rows
            remaining -= len(rows)
            if not remaining:
                return


def load_predictions(journal, expected_ids):
    predictions = {}
    journal.seek(0)
    while True:
        offset = journal.tell()
        line = journal.readline()
        if not line:
            break
        if not line.endswith(b"\n"):
            # An interrupted write may leave a partial last record.
            journal.truncate(offset)
            break
        row = json.loads(line)
        image_id, prediction = row["image_id"], row["prediction"]
        if image_id not in expected_ids or image_id in predictions:
            raise ValueError(f"Unexpected or duplicate image ID in checkpoint: {image_id}")
        if not isinstance(prediction, str) or not prediction.strip():
            raise ValueError(f"Empty prediction in checkpoint for image {image_id}")
        predictions[image_id] = prediction
    return predictions


def generate_missing(args, shards, limit, predictions, journal):
    disable_torch_init()
    model_path = str(args.model_path)
    model_name = get_model_name_from_path(model_path)
    tokenizer, model, image_processor, _ = load_pretrained_model(
        model_path, None, model_name, load_4bit=True, device="cuda"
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
    image_positions = (input_ids[0] == IMAGE_TOKEN_INDEX).nonzero(as_tuple=True)[0]
    if image_positions.numel() != 1:
        raise ValueError("Expected exactly one image placeholder in the prompt")
    image_start = image_positions.item()
    stop = conv.sep2 if conv.sep_style == SeparatorStyle.TWO else conv.sep

    model.config.use_fast_v = args.use_fast_v
    if args.use_fast_v:
        image_count = model.get_vision_tower().num_patches
        if args.fast_v_sys_length is not None and args.fast_v_sys_length != image_start:
            raise ValueError(f"--fast-v-sys-length must match the prompt's image start ({image_start})")
        if args.fast_v_image_token_length != image_count:
            raise ValueError(f"--fast-v-image-token-length must match the model ({image_count})")
        if args.fast_v_agg_layer >= model.config.num_hidden_layers:
            raise ValueError("--fast-v-agg-layer must be below the model's layer count")
        model.config.fast_v_inplace = args.fast_v_inplace
        model.config.fast_v_sys_length = image_start
        model.config.fast_v_image_token_length = image_count
        model.config.fast_v_attention_rank = args.fast_v_attention_rank
        model.config.fast_v_agg_layer = args.fast_v_agg_layer
        print(f"FastV image start: {image_start}, keep {args.fast_v_attention_rank}/{image_count}")
    model.model.reset_fastv()

    image_args = SimpleNamespace(image_aspect_ratio="pad")
    with torch.inference_mode(), tqdm(total=limit, initial=len(predictions), unit="image") as progress:
        for sample in iter_rows(shards, ["id", "media"], limit):
            image_id = sample["id"]
            if image_id in predictions:
                continue
            media = sample["media"]
            if not media or len(media) != 1 or not media[0]["bytes"]:
                raise ValueError(f"Expected one embedded image for ID {image_id}")
            with Image.open(io.BytesIO(media[0]["bytes"])) as image:
                image_tensor = process_images([image.convert("RGB")], image_processor, image_args)
            image_tensor = image_tensor.to(model.device, dtype=torch.float16)
            output_ids = model.generate(
                input_ids,
                images=image_tensor,
                do_sample=False,
                max_new_tokens=args.max_new_tokens,
                use_cache=False,
                output_attentions=args.use_fast_v,
                stopping_criteria=[KeywordsStoppingCriteria([stop], tokenizer, input_ids)],
            )
            caption = tokenizer.decode(
                output_ids[0, input_ids.shape[1]:], skip_special_tokens=True
            ).strip()
            if caption.endswith(stop):
                caption = caption[:-len(stop)].strip()
            if not caption:
                raise RuntimeError(f"Empty caption for image {image_id}")
            record = {"image_id": image_id, "prediction": caption}
            journal.write((json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8"))
            journal.flush()
            predictions[image_id] = caption
            progress.update()


def write_json(path, value):
    temp = path.with_name(path.name + ".tmp")
    with temp.open("w", encoding="utf-8") as output:
        json.dump(value, output, ensure_ascii=False, indent=2)
        output.write("\n")
    os.replace(temp, path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=DATA_DIR)
    parser.add_argument("--model-path", type=Path, required=True)
    parser.add_argument("--use-fast-v", action="store_true")
    parser.add_argument("--fast-v-inplace", action="store_true", help="Drop tokens instead of masking them")
    parser.add_argument("--fast-v-sys-length", type=int, help="Image token start, inferred if omitted")
    parser.add_argument("--fast-v-image-token-length", type=int, default=IMAGE_TOKEN_COUNT)
    parser.add_argument("--fast-v-attention-rank", type=int, default=FASTV_KEEP, help="Number of image tokens to keep")
    parser.add_argument("--fast-v-agg-layer", type=int, default=FASTV_LAYER, help="Layer K")
    parser.add_argument("--max-new-tokens", type=int, default=MAX_NEW_TOKENS)
    parser.add_argument("--limit", type=int, help="Optional smoke test size; default evaluates all 4500 images")
    parser.add_argument("--output-path", type=Path, required=True)
    args = parser.parse_args()
    if args.fast_v_inplace and not args.use_fast_v:
        parser.error("--fast-v-inplace requires --use-fast-v")
    if args.use_fast_v and (
        args.fast_v_agg_layer < 1 or not 1 <= args.fast_v_attention_rank <= args.fast_v_image_token_length
    ):
        parser.error("FastV requires K >= 1 and 1 <= attention rank <= image token length")
    if args.max_new_tokens < 1 or (args.limit is not None and not 2 <= args.limit <= VALIDATION_SIZE):
        parser.error("Use --max-new-tokens >= 1 and, if set, 2 <= --limit <= 4500")

    args.data_dir = args.data_dir.resolve(strict=True)
    args.model_path = args.model_path.resolve(strict=True)
    shards = sorted(args.data_dir.glob("validation-*.parquet"))
    total = sum(pq.ParquetFile(path).metadata.num_rows for path in shards)
    if total != VALIDATION_SIZE:
        raise ValueError(f"Expected {VALIDATION_SIZE} NoCaps validation images, found {total}")
    limit = args.limit if args.limit is not None else total
    references = {}
    for row in iter_rows(shards, ["id", "image_open_images_id", "answer"], limit):
        image_id = row["id"]
        captions = row["answer"]
        if image_id in references or not captions or len(captions) != 10 or not all(
            isinstance(caption, str) and caption.strip() for caption in captions
        ):
            raise ValueError(f"Duplicate ID or invalid reference captions for image {image_id}")
        references[image_id] = (row["image_open_images_id"], captions)
    if len(references) != limit:
        raise ValueError(f"Expected {limit} unique IDs, found {len(references)}")

    mode = "baseline"
    if args.use_fast_v:
        mode = "fastv_inplace" if args.fast_v_inplace else "fastv_mask"
    settings = {
        "mode": mode,
        "model_path": str(args.model_path),
        "load_4bit": True,
        "use_cache": False,
        "do_sample": False,
        "split": "validation",
        "data_dir": str(args.data_dir),
        "shards": [
            {"name": path.name, "size": path.stat().st_size, "mtime_ns": path.stat().st_mtime_ns}
            for path in shards
        ],
        "sample_count": limit,
        "prompt": PROMPT,
        "max_new_tokens": args.max_new_tokens,
        "fastv": {
            "layer": args.fast_v_agg_layer,
            "image_token_start": args.fast_v_sys_length,
            "image_tokens": args.fast_v_image_token_length,
            "keep_tokens": args.fast_v_attention_rank,
        } if args.use_fast_v else None,
    }
    output = args.output_path.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    manifest = output.with_name(output.name + ".settings.json")
    checkpoint = output.with_name(output.name + ".predictions.jsonl")
    with output.with_name(output.name + ".lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error(f"Another process is using this output: {output}")
        if manifest.exists():
            if json.loads(manifest.read_text(encoding="utf-8")) != settings:
                parser.error("Output path already belongs to different settings; use another path")
        elif checkpoint.exists() or output.exists():
            parser.error("Existing output has no run settings; use another path")
        else:
            write_json(manifest, settings)

        with checkpoint.open("a+b") as journal:
            predictions = load_predictions(journal, references)
            if output.exists():
                if len(predictions) != limit:
                    parser.error("Final report exists but its prediction checkpoint is incomplete")
                print(f"Already completed: {output}")
                return
            if len(predictions) < limit:
                generate_missing(args, shards, limit, predictions, journal)
            os.fsync(journal.fileno())

        samples = [
            {
                "image_id": image_id,
                "open_images_id": open_images_id,
                "prediction": predictions[image_id],
                "references": captions,
            }
            for image_id, (open_images_id, captions) in references.items()
        ]
        score = score_captions(samples)
        write_json(output, {**settings, "cider": score, "cider_x100": score * 100, "samples": samples})
        print(f"CIDEr for {limit} images: {score:.4f} (x100: {score * 100:.2f})")
        print(f"Results saved to {output}")


if __name__ == "__main__":
    main()
