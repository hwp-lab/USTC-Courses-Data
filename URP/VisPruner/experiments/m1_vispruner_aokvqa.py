import argparse
import json
import statistics
import time
from pathlib import Path
from types import SimpleNamespace

import torch
from datasets import load_from_disk

from llava.constants import IMAGE_TOKEN_INDEX, DEFAULT_IMAGE_TOKEN, DEFAULT_IM_START_TOKEN, DEFAULT_IM_END_TOKEN
from llava.conversation import conv_templates, SeparatorStyle
from llava.mm_utils import process_images, tokenizer_image_token, KeywordsStoppingCriteria
from llava.model.builder import load_pretrained_model
from llava.utils import disable_torch_init


DATASET_PATH = str(Path(__file__).resolve().parents[2] / "FastV/data/aokvqa/validation")
MODEL_PATH = str(Path(__file__).resolve().parents[2] / "models/llava-v1.5-7b")

TEMPLATE = """
Analyse the image and choose the best answer for the following question:
{question}
Options: {options}
Just output the letter of the correct answer."""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--visual-token-num", type=int, default=288)
    parser.add_argument("--important-ratio", type=float, default=0.5)
    parser.add_argument("--model-path", default=MODEL_PATH)
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()

    if not 1 <= args.visual_token_num <= 576:
        parser.error("--visual-token-num 必须在 1 到 576 之间")
    if not 0 <= args.important_ratio <= 1:
        parser.error("--important-ratio 必须在 0 到 1 之间")

    dataset = load_from_disk(DATASET_PATH)
    if len(dataset) != 1145:
        raise RuntimeError(f"预期 1145 题，实际读取到 {len(dataset)} 题")
    if not 1 <= args.limit <= len(dataset):
        parser.error("--limit 超出数据集范围")

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=False)

    disable_torch_init()
    tokenizer, model, image_processor, _ = load_pretrained_model(
        args.model_path,
        None,
        "llava-v1.5-7b",
        load_4bit=True,
        visual_token_num=args.visual_token_num,
        important_ratio=args.important_ratio,
    )
    model.eval()

    def predict(index):
        item = dataset[index]
        image = item["image"].convert("RGB")

        options = " ".join(
            f"({chr(ord('A') + i)}) {choice}"
            for i, choice in enumerate(item["choices"])
        )
        question = TEMPLATE.format(
            question=item["question"],
            options=options,
        )

        conversation = conv_templates["llava_v1"].copy()
        image_token = DEFAULT_IMAGE_TOKEN
        if model.config.mm_use_im_start_end:
            image_token = DEFAULT_IM_START_TOKEN + image_token + DEFAULT_IM_END_TOKEN
        conversation.append_message(
            conversation.roles[0],
            image_token + "\n" + question,
        )
        conversation.append_message(conversation.roles[1], None)

        input_ids = tokenizer_image_token(
            conversation.get_prompt(),
            tokenizer,
            IMAGE_TOKEN_INDEX,
            return_tensors="pt",
        ).unsqueeze(0).to(model.device)

        image_tensor = process_images(
            [image],
            image_processor,
            SimpleNamespace(image_aspect_ratio="pad"),
        ).to(model.device, dtype=torch.float16)

        stop = conversation.sep if conversation.sep_style != SeparatorStyle.TWO else conversation.sep2
        stopping = KeywordsStoppingCriteria([stop], tokenizer, input_ids)

        torch.cuda.synchronize()
        torch.cuda.reset_peak_memory_stats()
        start = time.perf_counter()

        with torch.inference_mode():
            output_ids, token_count = model.generate(
                input_ids,
                images=image_tensor,
                image_sizes=[image.size],
                do_sample=False,
                max_new_tokens=1,
                use_cache=False,
                stopping_criteria=[stopping],
                output_attentions=True,
                output_scores=True,
                return_dict_in_generate=True,
            )

        torch.cuda.synchronize()
        elapsed = time.perf_counter() - start
        peak_mib = torch.cuda.max_memory_allocated() / 1024**2

        prediction = tokenizer.batch_decode(
            output_ids.sequences,
            skip_special_tokens=True,
        )[0].strip()

        label = chr(ord("A") + item["correct_choice_idx"])

        return {
            "index": index,
            "prediction": prediction,
            "label": label,
            "correct": label in prediction,
            "visual_token_num": str(token_count),
            "generate_seconds": elapsed,
            "peak_allocated_mib": peak_mib,
        }

    print("预热中……", flush=True)
    for index in range(min(5, args.limit)):
        predict(index)

    rows = []
    result_path = output_dir / "predictions.jsonl"

    with result_path.open("x", encoding="utf-8") as output:
        for index in range(args.limit):
            row = predict(index)
            rows.append(row)
            output.write(json.dumps(row, ensure_ascii=False) + "\n")
            output.flush()

            if (index + 1) % 50 == 0 or index + 1 == args.limit:
                print(f"已完成 {index + 1}/{args.limit}", flush=True)

    correct = sum(row["correct"] for row in rows)

    summary = {
        "experiment": "A2" if args.important_ratio != 0.5 else "M1",
        "method": "VisPruner",
        "model": args.model_path,
        "dataset": "A-OKVQA validation",
        "samples": len(rows),
        "correct": correct,
        "accuracy": correct / len(rows),
        "requested_visual_tokens": args.visual_token_num,
        "important_ratio": args.important_ratio,
        "warmup_samples": min(5, args.limit),
        "timing_scope": "synchronized model.generate including image encoding; excludes data loading, preprocessing, tokenization and model loading",
        "reported_visual_tokens": sorted(
            {row["visual_token_num"] for row in rows}
        ),
        "mean_generate_seconds": statistics.mean(
            row["generate_seconds"] for row in rows
        ),
        "median_generate_seconds": statistics.median(
            row["generate_seconds"] for row in rows
        ),
        "max_peak_allocated_mib": max(
            row["peak_allocated_mib"] for row in rows
        ),
    }

    summary_path = output_dir / "summary.json"
    with summary_path.open("x", encoding="utf-8") as output:
        json.dump(summary, output, ensure_ascii=False, indent=2)

    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"逐题结果：{result_path}")
    print(f"汇总结果：{summary_path}")


if __name__ == "__main__":
    main()
