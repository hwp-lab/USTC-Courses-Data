"""Shared POPE dataset, generation timing, and score reporting."""
import argparse
from collections import Counter
from contextlib import nullcontext
from importlib import metadata
import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess
import time
from types import SimpleNamespace

import torch
from PIL import Image

from llava.constants import (
    DEFAULT_IMAGE_TOKEN, DEFAULT_IM_END_TOKEN, DEFAULT_IM_START_TOKEN, IMAGE_TOKEN_INDEX,
)
from llava.conversation import conv_templates
from llava.mm_utils import process_images, tokenizer_image_token
from llava.model.builder import load_pretrained_model
from llava.utils import disable_torch_init


URP = Path(__file__).resolve().parents[2]
DATA = URP / "datasets/pope"
SPLITS = {"random": 2910, "popular": 3000, "adversarial": 3000}
PATCHES = 576
WARMUP = 5


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def load_questions():
    manifest = DATA / "llava_pope_test.jsonl"
    questions = read_jsonl(manifest)
    ids = [row["question_id"] for row in questions]
    if len(set(ids)) != len(ids) or Counter(row["category"] for row in questions) != SPLITS:
        raise ValueError("Unexpected POPE manifest or duplicate question ID")
    images = {row["image"] for row in questions}
    if len(images) != 500 or any(not (DATA / "val2014" / name).is_file() for name in images):
        raise ValueError("Missing POPE images")
    for split, count in SPLITS.items():
        rows = [row for row in questions if row["category"] == split]
        labels = read_jsonl(DATA / "coco" / f"coco_pope_{split}.json")
        if len(labels) != count:
            raise ValueError(f"Unexpected label count for {split}")
        for row, answer in zip(rows, labels):
            if (row["image"], row["text"].splitlines()[0]) != (answer["image"], answer["text"]):
                raise ValueError(f"Mismatched POPE label for {row['question_id']}")
            if answer["label"] not in ("yes", "no"):
                raise ValueError("Expected a yes/no label")
            row["label"] = answer["label"]
    return questions, hashlib.sha256(manifest.read_bytes()).hexdigest()


def score(rows):
    def ratio(num, denom):
        return num / denom if denom else 0.0

    result = {}
    for split in SPLITS:
        samples = [row for row in rows if row["category"] == split]
        if not samples:
            continue
        # Match LLaVA's official POPE parser and count non-binary responses separately.
        counts = Counter()
        invalid = 0
        strict_correct = 0
        for row in samples:
            text = row["text"].split(".", 1)[0].replace(",", "")
            answer = "no" if {"No", "not", "no"}.intersection(text.split(" ")) else "yes"
            counts[row["label"], answer] += 1
            strict = row["text"].strip().lower().rstrip(".,!?")
            invalid += strict not in ("yes", "no")
            strict_correct += strict == row["label"]
        tp, fp = counts["yes", "yes"], counts["no", "yes"]
        tn, fn = counts["no", "no"], counts["yes", "no"]
        result[split] = {
            "samples": len(samples), "tp": tp, "fp": fp, "tn": tn, "fn": fn,
            "f1_x100": 100 * ratio(2 * tp, 2 * tp + fp + fn),
            "accuracy": ratio(tp + tn, len(samples)),
            "strict_accuracy": ratio(strict_correct, len(samples)),
            "precision": ratio(tp, tp + fp), "recall": ratio(tp, tp + fn),
            "yes_ratio": ratio(tp + fp, len(samples)), "invalid_answers": invalid,
        }
    return {
        "splits": result,
        "mean_f1_x100": statistics.mean(group["f1_x100"] for group in result.values())
        if set(result) == set(SPLITS) else None,
        "invalid_answers": sum(group["invalid_answers"] for group in result.values()),
    }


def save_json(path, data):
    staging = path.with_suffix(".json.part")
    staging.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    staging.replace(path)


def random_selection(method, case):
    from llava.model.llava_arch import LlavaMetaForCausalLM
    from contextlib import contextmanager

    @contextmanager
    def patched():
        original = LlavaMetaForCausalLM.encode_images
        generator = torch.Generator(device="cpu").manual_seed(case.seed)
        state = {"calls": 0, "first_indices": None, "first_important_indices": None}

        def encode(model, images):
            tower = model.get_model().get_vision_tower()
            if method == "vispruner":
                features, attentions = tower(images, output_attentions=True)
            else:
                features, attentions = tower(images)
            if features.shape[:2] != (1, PATCHES):
                raise RuntimeError(f"Unexpected random selector input: {features.shape}")
            if case.strategy == "important_random":
                ranked = attentions.mean(dim=1).argsort(dim=-1, descending=True)[0]
                important = ranked[:case.keep // 2]
                remaining = ranked[case.keep // 2:]
                draw = torch.randperm(len(remaining), generator=generator)[:case.keep - len(important)]
                indices = torch.cat((important, remaining[draw.to(remaining.device)]))
            else:
                important = None
                indices = torch.randperm(PATCHES, generator=generator)[:case.keep].to(features.device)
            state["calls"] += 1
            if state["first_indices"] is None:
                state["first_indices"] = indices.tolist()
                if important is not None:
                    state["first_important_indices"] = important.tolist()
            mask = torch.zeros((1, PATCHES), dtype=torch.bool, device=features.device)
            mask[0, indices] = True
            projected = model.get_model().mm_projector(features)
            if method == "fastervlm":
                return projected, mask, attentions.mean(dim=1)
            return projected, mask

        LlavaMetaForCausalLM.encode_images = encode
        try:
            yield state
        finally:
            LlavaMetaForCausalLM.encode_images = original

    return patched()


def check_quantization(model):
    config = model.config.quantization_config
    if not isinstance(config, dict):
        config = config.to_dict()
    expected = {
        "load_in_4bit": True,
        "bnb_4bit_compute_dtype": "float16",
        "bnb_4bit_use_double_quant": True,
        "bnb_4bit_quant_type": "nf4",
    }
    actual = {key: config.get(key) for key in expected}
    actual["bnb_4bit_compute_dtype"] = str(actual["bnb_4bit_compute_dtype"]).removeprefix("torch.")
    if actual != expected:
        raise RuntimeError(f"Unexpected quantization: {actual}")
    return actual


def run_case(adapter, #python模块对象，代表当前使用的方法
            model, tokenizer, processor, #加载好的模型+分词器+图片处理器
            questions,
            case, #保存实验设置
            output, settings, smoke):
    output.mkdir(parents=True, exist_ok=False)
    adapter.configure(model, case)  #pope_fastv.py里面定义
    decoder = model.get_model()
    observation = {}

    def observe(key):   #观察函数，用来观察token数
        def hook(_layer, inputs, kwargs):
            hidden = inputs[0] if inputs else kwargs["hidden_states"]
            observation[key] = int(hidden.shape[1])
            if key == "first":
                observation["use_cache"] = bool(kwargs.get("use_cache"))
        return hook

    cut_layer = case.layer if adapter.method == "fastv" and case.strategy != "baseline" else 0
    hooks = [decoder.layers[0].register_forward_pre_hook(observe("first"), with_kwargs=True)]
    if cut_layer:
        hooks.append(decoder.layers[cut_layer].register_forward_pre_hook(observe("after"), with_kwargs=True))
    image_marker = DEFAULT_IMAGE_TOKEN  #<image
    if model.config.mm_use_im_start_end:
        image_marker = DEFAULT_IM_START_TOKEN + image_marker + DEFAULT_IM_END_TOKEN

    #执行一个问题的推理
    def infer(row, measure):
        with Image.open(DATA / "val2014" / row["image"]) as source:
            image = source.convert("RGB")
        conversation = conv_templates["vicuna_v1"].copy()
        conversation.append_message(conversation.roles[0], image_marker + "\n" + row["text"])
        conversation.append_message(conversation.roles[1], None)
        input_ids = tokenizer_image_token(
            conversation.get_prompt(),
            tokenizer,
            IMAGE_TOKEN_INDEX, #图像token占位符
            return_tensors="pt" #返回Pytorch张量
        ).unsqueeze(0)
        positions = (input_ids[0] == IMAGE_TOKEN_INDEX).nonzero(as_tuple=True)[0]
        if positions.numel() != 1:
            raise RuntimeError("Expected exactly one image placeholder")
        image_start = positions.item()
        adapter.set_image_position(model, case, image_start)
        images = process_images(
            [image], #只装当前图片的列表
            processor,
            SimpleNamespace(image_aspect_ratio="pad")
        ).to(model.device, dtype=torch.float16)
        input_ids = input_ids.to(model.device)
        observation.clear() #清空上题观察记录
        if measure:
            torch.cuda.synchronize()
            torch.cuda.reset_peak_memory_stats()    #重置峰值显存统计
            start = time.perf_counter() #记录开始时间
        with torch.inference_mode():
            sequences = adapter.generate(model, input_ids, images, image.size, case)
        if measure:
            torch.cuda.synchronize()
            seconds = time.perf_counter() - start   #记录耗时
            peak = torch.cuda.max_memory_allocated() / 1024**2
        text_tokens = input_ids.shape[1] - 1
        before = observation["first"] - text_tokens
        retained = observation.get("after", observation["first"]) - text_tokens
        expected_before = PATCHES if adapter.method == "fastv" else case.keep
        if (before, retained) != (expected_before, case.keep):
            raise RuntimeError(f"Unexpected visual-token counts: before={before}, after={retained}, expected={case.keep}")
        if observation["use_cache"] != adapter.use_cache:
            raise RuntimeError(f"Unexpected decoder cache setting: {observation['use_cache']}")
        if sequences.ndim != 2 or sequences.shape[0] != 1 or sequences.shape[1] != 1:
            raise RuntimeError(f"Expected one new token, got shape {sequences.shape}")
        token_id = int(sequences[0, 0].item())
        text = tokenizer.decode([token_id], skip_special_tokens=True).strip()
        if not measure:
            return None
        return {
            "question_id": row["question_id"], "category": row["category"],
            "image": row["image"], "label": row["label"], "text": text,
            "token_id": token_id, "visual_token_count": retained, "image_token_start": image_start,
            "generate_seconds": seconds, "peak_allocated_mib": peak,
        }

    print(f"START {output} strategy={case.strategy} keep={case.keep} count={len(questions)}", flush=True)
    results = []
    context = adapter.selection(model, case) if case.seed is not None else nullcontext()
    try:
        with context as random_state:
            for row in questions[:WARMUP]:
                infer(row, False)
            with (output / "predictions.jsonl").open("x", encoding="utf-8", buffering=1) as stream:
                for index, row in enumerate(questions, start=1):
                    result = infer(row, True)
                    results.append(result)
                    stream.write(json.dumps(result, ensure_ascii=False) + "\n")
                    if index == 1 or index % 250 == 0:
                        print(f"Measured {index}/{len(questions)}", flush=True)
            if random_state is not None and random_state["calls"] != WARMUP + len(questions):
                raise RuntimeError("Random selector did not run once per inference")
    finally:
        for hook in hooks:
            hook.remove()

    if [row["question_id"] for row in results] != [row["question_id"] for row in questions]:
        raise RuntimeError("Prediction IDs are missing, duplicated, or out of order")
    scores = score(results)
    if smoke and scores["invalid_answers"] == len(results):
        raise RuntimeError("All smoke-test answers were non-binary")
    times = [row["generate_seconds"] for row in results]
    summary = {
        **settings, "case": vars(case), "samples": len(results), "warmup_samples": WARMUP,
        "kept_visual_tokens": case.keep, "use_cache": observation["use_cache"],
        "mean_seconds": statistics.mean(times), "median_seconds": statistics.median(times),
        "max_peak_allocated_mib": max(row["peak_allocated_mib"] for row in results),
        "quality": scores, "selection": random_state,
        "timing_scope": "CUDA-synchronized model.generate, including vision encoding and pruning",
    }
    save_json(output / "summary.json", summary)
    print(f"DONE {output}: mean={summary['mean_seconds']:.4f}s F1={scores['mean_f1_x100']} invalid={scores['invalid_answers']}", flush=True)


def main(adapter):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-size", choices=("7b", "13b"), required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--keep-tokens", type=int, default=288)
    parser.add_argument("--layer", type=int, default=2)
    parser.add_argument("--important-ratio", type=float, default=0.5)
    parser.add_argument("--strategy", choices=("original", "baseline", "random", "important_random"), default="original")
    parser.add_argument("--seed", type=int)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--limit", type=int, help="First N questions for a specified-case smoke test")
    args = parser.parse_args()
    if args.limit is not None and (args.smoke or not 5 <= args.limit <= 8910):
        parser.error('--limit must be 5..8910 and cannot be combined with --smoke')
    if not (1 <= args.keep_tokens <= PATCHES and 1 <= args.layer <= 5 and 0 <= args.important_ratio <= 1):
        parser.error("Invalid token, layer or important-ratio setting")
    if (args.strategy in ("random", "important_random")) != (args.seed is not None):
        parser.error("Random strategies require a seed")
    if args.strategy == "baseline" and (adapter.method != "fastv" or args.keep_tokens != PATCHES):
        parser.error("Use FastV and 576 tokens for the shared baseline")
    if args.strategy == "important_random" and (adapter.method != "vispruner" or args.important_ratio != 0.5):
        parser.error("The important-plus-random control requires VisPruner and important ratio 0.5")
    if torch.cuda.device_count() != 1:
        raise RuntimeError("Expose exactly one GPU with CUDA_VISIBLE_DEVICES")
    questions, manifest_hash = load_questions()
    model_path = URP / "models" / f"llava-v1.5-{args.model_size}"
    disable_torch_init()
    print(f"Loading {adapter.method} {model_path} on {os.environ.get('CUDA_VISIBLE_DEVICES')}", flush=True)
    tokenizer, model, processor, _ = load_pretrained_model(
        str(model_path), None, model_path.name, load_4bit=True, device="cuda", **adapter.load_options
    )
    model.eval()
    tower = model.get_vision_tower()
    if tower.dtype != torch.float16 or tower.num_patches != PATCHES:
        raise RuntimeError(f"Unexpected vision tower: dtype={tower.dtype}, patches={tower.num_patches}")
    settings = {
        "method": adapter.method, "model_path": str(model_path), "model_size": args.model_size,
        "vision_encoder_dtype": str(tower.dtype), "quantization": check_quantization(model),
        "manifest_sha256": manifest_hash, "dataset_path": str(DATA),
        "template": "vicuna_v1", "image_aspect_ratio": "pad", "max_new_tokens": 1,
        "do_sample": False, "num_beams": 1, "batch_size": 1,
        "gpu_name": torch.cuda.get_device_name(0), "gpu_uuid": os.environ.get("CUDA_VISIBLE_DEVICES"),
        "attention_class": type(model.get_model().layers[0].self_attn).__name__,
        "torch": torch.__version__, "cuda": torch.version.cuda,
        "transformers": metadata.version("transformers"), "bitsandbytes": metadata.version("bitsandbytes"),
        "git_revision": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
    }
    if args.smoke:
        for split in SPLITS:
            examples = []
            for label in ("yes", "no"):
                row = next(row for row in questions if row["category"] == split and row["label"] == label)
                examples.append({**row, "text": label})
            if score(examples)["splits"][split]["f1_x100"] != 100:
                raise RuntimeError(f"POPE scorer smoke test failed for {split}")
        args.output_dir.mkdir(parents=True, exist_ok=False)
        for name, case in adapter.smoke_cases(args.model_size):
            run_case(adapter, model, tokenizer, processor, questions[:5], case, args.output_dir / name, settings, True)
        print(f"SMOKE PASSED {args.output_dir}", flush=True)
    else:
        case = SimpleNamespace(keep=args.keep_tokens, layer=args.layer, important_ratio=args.important_ratio,
                               strategy=args.strategy, seed=args.seed)
        selected = questions if args.limit is None else questions[:args.limit]
        run_case(adapter, model, tokenizer, processor, selected, case, args.output_dir, settings, args.limit is not None)
