"""One process per configuration round, using the selected method's existing environment."""
import argparse
import copy
import importlib.util
from importlib.metadata import version
import io
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import time
import traceback
from types import SimpleNamespace

from common import digest, file_sha, now, read, require, save, split_generated_ids, statistics_for


def install_generation_config(model, config):
    # HF 4.37.2 greedy_search falls back to self.generation_config.eos_token_id
    # even when generate(generation_config=...) explicitly has EOS=None.
    model.generation_config = copy.deepcopy(config)


def evaluator(repo):
    name = "m3_nocaps.py" if repo.name == "FasterVLM" else "m3_vispruner_nocaps.py"
    spec = importlib.util.spec_from_file_location("existing_nocaps", repo / "experiments" / name)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def prepare(urp, output):
    """Reuse FasterVLM's archived seed45 loader; snapshot original encoded bytes once."""
    source = evaluator(urp / "FasterVLM")
    rows = source.load_samples(1000)
    require(len(rows) == 1000 and len({r['id'] for r in rows}) == 1000, "Invalid seed45 pool")
    ids = random.Random(20261119).sample([r["id"] for r in rows], 200)
    by_id = {r["id"]: r for r in rows}
    output.mkdir(parents=True, exist_ok=False)
    (output / "images").mkdir()
    samples = []
    for index, image_id in enumerate(ids):
        row = by_id[image_id]
        data = row["media"][0]["bytes"]
        path = output / "images" / f"{index:03d}.bin"
        path.write_bytes(data)
        samples.append(dict(image_id=image_id, open_images_id=row["image_open_images_id"],
                            references=row["answer"], file=str(path.relative_to(output)), sha256=file_sha(path)))
    snapshot = {"selection_seed": 20261119, "pool_seed": 45, "sample_ids": ids,
                "ordered_ids_sha256": digest(ids), "pool_ids_sha256": digest([r["id"] for r in rows]),
                "pool_reference": str(source.FASTV_REPORT), "pool_reference_sha256": file_sha(source.FASTV_REPORT),
                "samples": samples, "prompt": source.PROMPT}
    save(output / "snapshot.json", snapshot)
    (output / "image_ids.json").write_text(json.dumps(ids, ensure_ascii=False, indent=2) + "\n")
    (output / "image_ids.sha256").write_text(digest(ids) + "  canonical_ordered_image_ids\n")
    print(json.dumps({"prepared": str(output), "images": len(ids), "sha256": digest(ids)}), flush=True)


def run(args):
    urp, out = args.urp.resolve(), args.output.resolve()
    manifest, job = read(out / "manifest.json"), read(args.job)
    attempt = args.attempt.resolve()
    repo = urp / job["method"]
    sys.path.insert(0, str(repo))
    import torch
    from PIL import Image
    from transformers import GenerationConfig, StoppingCriteriaList
    from llava.constants import IMAGE_TOKEN_INDEX, DEFAULT_IMAGE_TOKEN, DEFAULT_IM_START_TOKEN, DEFAULT_IM_END_TOKEN
    from llava.conversation import conv_templates, SeparatorStyle
    from llava.mm_utils import process_images, tokenizer_image_token, KeywordsStoppingCriteria
    from llava.model.builder import load_pretrained_model
    from llava.utils import disable_torch_init
    from llava.model.llava_arch import LlavaMetaForCausalLM

    require(torch.cuda.device_count() == 1, "Expose exactly one GPU")
    require(os.environ["CUDA_VISIBLE_DEVICES"] == manifest["gpu_uuid"], "Wrong physical GPU")
    torch.manual_seed(20261119)
    original = evaluator(repo)
    snapshot = read(out / "data/snapshot.json")
    require(digest(snapshot) == manifest["snapshot_sha256"], "Changed image snapshot")
    require(original.PROMPT == snapshot["prompt"], "Existing prompt differs")
    require(snapshot["sample_ids"] == manifest["sample_ids"], "Sample order changed")
    for entry in snapshot["samples"]:
        require(file_sha(out / "data" / entry["file"]) == entry["sha256"], "Image bytes changed")
    # This is the same process-local baseline opt-in as run_unpruned_baseline.py.
    LlavaMetaForCausalLM.disable_visual_pruning = job["keep"] == 576
    disable_torch_init()
    model_path = urp / "models/llava-v1.5-7b"
    options = dict(load_4bit=True, visual_token_num=job["keep"],
                   attn_implementation=manifest["attention_backend"])
    if repo.name == "VisPruner":
        options["important_ratio"] = .5
    tokenizer, model, processor, _ = load_pretrained_model(str(model_path), None, model_path.name, **options)
    model.eval()
    tower = model.get_vision_tower()
    require(tower.dtype == torch.float16 and tower.num_patches == 576, "Expected FP16 CLIP with 576 patches")
    quant = model.config.quantization_config
    quant = quant.to_dict() if hasattr(quant, "to_dict") else quant
    compute = str(quant.get("bnb_4bit_compute_dtype"))
    require(compute in ("float16", "torch.float16"), "Wrong NF4 compute dtype")
    quantization = {"load_in_4bit": bool(getattr(model, "is_loaded_in_4bit", False)),
                    "quant_type": quant["bnb_4bit_quant_type"],
                    "double_quant": quant["bnb_4bit_use_double_quant"], "compute_dtype": "torch.float16"}
    require(quantization == {"load_in_4bit": True, "quant_type": "nf4", "double_quant": True,
                             "compute_dtype": "torch.float16"}, "Expected existing 4-bit NF4 double quantization")
    torch.cuda.synchronize()
    model_memory = torch.cuda.memory_allocated() / 1024**2
    model_reserved = torch.cuda.memory_reserved() / 1024**2
    marker = DEFAULT_IMAGE_TOKEN
    if model.config.mm_use_im_start_end:
        marker = DEFAULT_IM_START_TOKEN + marker + DEFAULT_IM_END_TOKEN
    conv = conv_templates["llava_v1"].copy()
    conv.append_message(conv.roles[0], marker + "\n" + original.PROMPT)
    conv.append_message(conv.roles[1], None)
    input_ids = tokenizer_image_token(conv.get_prompt(), tokenizer, IMAGE_TOKEN_INDEX,
                                      return_tensors="pt").unsqueeze(0).to(model.device)
    require((input_ids == IMAGE_TOKEN_INDEX).sum().item() == 1, "Expected one image placeholder")
    text_tokens = input_ids.shape[1] - 1
    stop = conv.sep2 if conv.sep_style == SeparatorStyle.TWO else conv.sep
    require(stop == tokenizer.eos_token, "Natural separator must match existing EOS semantics")
    # Both pass inputs_embeds to HF. 4.37.2 prepends a synthetic BOS ID;
    # decoder-step auditing below verifies and removes that prefix explicitly.
    config = copy.deepcopy(model.generation_config)
    config.do_sample, config.num_beams, config.num_return_sequences = False, 1, 1
    config.use_cache = True
    config.output_attentions, config.output_scores, config.output_hidden_states = False, False, False
    config.return_dict_in_generate = False
    config.pad_token_id = tokenizer.pad_token_id if tokenizer.pad_token_id is not None else tokenizer.eos_token_id
    config.eos_token_id = tokenizer.eos_token_id
    config.forced_eos_token_id, config.forced_bos_token_id = None, None
    config.min_length, config.min_new_tokens = 0, 0
    config.max_new_tokens = 64
    stopping = StoppingCriteriaList()
    if job["mode"] == "fixed32":
        config.max_new_tokens = config.min_new_tokens = 32
        # Override the config itself, not only the kwargs: EOS fallback must be disabled.
        config.eos_token_id = None
    elif repo.name == "VisPruner":
        stopping.append(KeywordsStoppingCriteria([stop], tokenizer, input_ids[:, :0]))
    install_generation_config(model, config)
    generation = {k: getattr(config, k, None) for k in (
        "do_sample", "num_beams", "num_return_sequences", "use_cache", "output_attentions",
        "output_hidden_states", "output_scores", "return_dict_in_generate", "pad_token_id",
        "eos_token_id", "bos_token_id", "forced_eos_token_id", "forced_bos_token_id", "min_new_tokens", "max_new_tokens")}
    attention_classes = sorted({type(layer.self_attn).__name__ for layer in model.model.layers})
    meta = {"job": job, "manifest_sha256": digest(manifest), "started_at": now(),
            "model_path": str(model_path), "model_dtype": str(model.dtype),
            "embedding_dtype": str(model.model.embed_tokens.weight.dtype), "vision_dtype": str(tower.dtype),
            "quantization": quantization, "quantization_full": quant, "generation": generation,
            "model_generation_eos_token_id": model.generation_config.eos_token_id,
            "stopping_criteria": [type(x).__name__ for x in stopping], "batch_size": 1,
            "backend": manifest["attention_backend"], "lm_attention_classes": attention_classes,
            "vision_attention_classes": sorted({type(x.self_attn).__name__ for x in tower.vision_tower.vision_model.encoder.layers}),
            "visual_pruning_disabled": job["keep"] == 576, "important_ratio": .5 if repo.name == "VisPruner" else None,
            "gpu_uuid": manifest["gpu_uuid"], "gpu_name": torch.cuda.get_device_name(0),
            "host": __import__('socket').gethostname(), "versions": {name: version(name) for name in
            ("torch", "transformers", "bitsandbytes", "accelerate", "pyarrow")},
            "cuda_runtime": torch.version.cuda, "git_revision": subprocess.check_output(
                ["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip(),
            "code_sha256": manifest["code_sha256"], "sample_ids_sha256": digest(manifest["sample_ids"]),
            "model_loaded_allocated_mib": model_memory, "model_loaded_reserved_mib": model_reserved,
            "timing_scope": "CUDA-synchronized model.generate, including vision and pruning; excludes I/O, preprocessing, tokenization, logging, scoring and loading",
            "audit": "One CLIP prehook and decoder layer-0 prehook; CPU bookkeeping only, identical for all configurations; no additional encoding/synchronization"}
    require(meta["versions"] == manifest["environment_versions"][repo.name], "Installed packages changed during the sweep")
    save(attempt / "metadata.json", meta)
    save(attempt / "model_config.json", model.config.to_dict())
    observation = {}

    def vision_hook(_module, inputs, kwargs):
        observation.setdefault("vision_flags", []).append(bool(kwargs.get("output_attentions", False)))

    def decoder_hook(_module, inputs, kwargs):
        hidden = inputs[0] if inputs else kwargs["hidden_states"]
        observation.setdefault("lengths", []).append(int(hidden.shape[1]))
        observation.setdefault("cache", []).append(bool(kwargs.get("use_cache", False)))
        if len(observation["lengths"]) > 1:
            observation.setdefault("cache_present", []).append(kwargs.get("past_key_value") is not None)

    hooks = [tower.vision_tower.register_forward_pre_hook(vision_hook, with_kwargs=True),
             model.model.layers[0].register_forward_pre_hook(decoder_hook, with_kwargs=True)]
    by_id = {row["image_id"]: row for row in snapshot["samples"]}

    def infer(image_id, measure):
        entry = by_id[image_id]
        # All image reading/preprocessing is completed before the first sync.
        with Image.open(out / "data" / entry["file"]) as source:
            size = source.size
            tensor = process_images([source.convert("RGB")], processor,
                                    SimpleNamespace(image_aspect_ratio="pad"))
        tensor = tensor.to(model.device, dtype=torch.float16)
        observation.clear()
        before = torch.cuda.memory_allocated() / 1024**2
        with torch.inference_mode():
            torch.cuda.synchronize()
            if measure:
                torch.cuda.reset_peak_memory_stats()
            start = time.perf_counter()
            returned = model.generate(input_ids, images=tensor, image_sizes=[size],
                                      generation_config=config, stopping_criteria=stopping)
            torch.cuda.synchronize()
            elapsed = time.perf_counter() - start
            peak = torch.cuda.max_memory_allocated() / 1024**2 if measure else None
        sequences, kept = returned[:2]
        require(sequences.ndim == 2 and sequences.shape[0] == 1, "Unexpected output return shape")
        token_ids = sequences[0].tolist()
        raw_length = len(token_ids)
        lengths, cache = observation.get("lengths", []), observation.get("cache", [])
        prefix_error = None
        try:
            generated_ids, prefix_ids = split_generated_ids(token_ids, len(lengths), config.bos_token_id)
        except ValueError as exc:
            generated_ids, prefix_ids, prefix_error = token_ids, [], str(exc)
        generated_length = len(generated_ids)
        caption = tokenizer.decode(generated_ids, skip_special_tokens=True).strip()
        if caption.endswith(stop):
            caption = caption[:-len(stop)].strip()
        flags = observation.get("vision_flags", [])
        observed_visual = lengths[0] - text_tokens if lengths else None
        errors = []
        if prefix_error:
            errors.append(prefix_error)
        if kept != job["keep"] or observed_visual != job["keep"]:
            errors.append(f"Visual tokens returned={kept}, observed={observed_visual}, expected={job['keep']}")
        if generated_length != len(lengths) or (job["mode"] == "fixed32" and generated_length != 32):
            errors.append(f"Length generated={generated_length}, raw={raw_length}, forward_steps={len(lengths)}, expected={'32' if job['mode']=='fixed32' else '1..64'}")
        if not 1 <= generated_length <= (32 if job["mode"] == "fixed32" else 64):
            errors.append("Output length out of range")
        if not cache or not all(cache) or (len(lengths) > 1 and
                (not all(observation.get("cache_present", [])) or any(n != 1 for n in lengths[1:]))):
            errors.append("KV cache was disabled or not reused")
        if flags != [job["keep"] != 576]:
            errors.append(f"Unexpected CLIP attention flags: {flags}")
        if job["mode"] == "natural" and not caption:
            errors.append("Empty natural-stopping caption")
        record = {"job": job, "image_id": image_id, "open_images_id": entry["open_images_id"],
                  "visual_tokens": int(kept), "observed_visual_tokens": observed_visual,
                  "generated_tokens": generated_length, "raw_sequence_length": raw_length,
                  "sequence_prefix_ids": prefix_ids,
                  "decoder_forward_calls": len(lengths), "cache_observed": bool(cache) and all(cache),
                  "vision_attention_output": flags[0] if flags else None,
                  "generate_seconds": elapsed if measure else None, "peak_allocated_mib": peak,
                  "allocated_before_generate_mib": before, "validation_errors": errors,
                  "prediction": caption if job["mode"] == "natural" else None,
                  "references": entry["references"] if job["mode"] == "natural" else None}
        # Drop the entire returned tuple, including FasterVLM's CLS attention,
        # and all per-image CUDA tensors before the next image is prepared.
        del sequences, returned, tensor
        record["allocated_after_release_mib"] = torch.cuda.memory_allocated() / 1024**2
        return record

    rows = []
    try:
        with (attempt / "warmup.jsonl").open("x", encoding="utf-8", buffering=1) as stream:
            for image_id in manifest["warmup_ids"]:
                row = infer(image_id, False)
                stream.write(json.dumps(row, ensure_ascii=False) + "\n")
                require(not row["validation_errors"], str(row["validation_errors"]))
        with (attempt / "predictions.jsonl").open("x", encoding="utf-8", buffering=1) as stream:
            for i, image_id in enumerate(manifest["sample_ids"][:manifest["measure_count"]]):
                row = infer(image_id, True)
                stream.write(json.dumps(row, ensure_ascii=False) + "\n")
                rows.append(row)
                require(not row["validation_errors"], str(row["validation_errors"]))
                if i % 20 == 0:
                    print(f"{now()} measured {i+1}/{manifest['measure_count']}", flush=True)
    finally:
        for hook in hooks:
            hook.remove()
    summary = {**statistics_for(rows), "finished_at": now()}
    # Reuse the existing scorer, outside every timed interval. A scorer failure
    # is recorded separately; it does not invalidate an otherwise sound timing run.
    if job["mode"] == "natural":
        try:
            if repo.name == "FasterVLM":
                summary["cider_x100"] = original.score_captions(attempt)["cider_x100"]
            else:
                score, _ = original.score_captions([{**row, "references": list(row["references"])} for row in rows])
                summary["cider_x100"] = 100 * score
        except Exception as exc:
            summary["scoring_error"] = str(exc)
            print("Offline CIDEr failed: " + traceback.format_exc(), flush=True)
    save(attempt / "summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--urp", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--job", type=Path)
    parser.add_argument("--attempt", type=Path)
    args = parser.parse_args()
    try:
        if args.prepare:
            prepare(args.urp, args.output)
        else:
            run(args)
    except BaseException as exc:
        if args.attempt and args.attempt.exists():
            save(args.attempt / "worker_error.json", {"error": str(exc), "traceback": traceback.format_exc(), "time": now()})
        raise


if __name__ == "__main__":
    main()
