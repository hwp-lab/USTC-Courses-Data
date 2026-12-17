"""Evaluate VisPruner on the fixed NoCaps subset used by FastV."""

import argparse
import io
import json
import os
import statistics
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import pyarrow.parquet as pq
import torch
from PIL import Image
from tqdm import tqdm

from llava.constants import (
    DEFAULT_IMAGE_TOKEN,
    DEFAULT_IM_END_TOKEN,
    DEFAULT_IM_START_TOKEN,
    IMAGE_TOKEN_INDEX,
)
from llava.conversation import SeparatorStyle, conv_templates
from llava.mm_utils import (
    KeywordsStoppingCriteria,
    get_model_name_from_path,
    process_images,
    tokenizer_image_token,
)
from llava.model.builder import load_pretrained_model
from llava.utils import disable_torch_init


URP_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = URP_DIR / 'datasets/nocaps/hf_mm_eval_c65247e'
FASTV_DIR = URP_DIR / 'FastV'
SAMPLE_FILE = FASTV_DIR / '../analysis/nocaps_ids.json'
PROMPT = 'Describe the image in one sentence.'
SAMPLE_COUNT = 1000
WARMUP_COUNT = 5
KEEP_TOKENS = 288
IMPORTANT_RATIO = 0.5


def load_samples(limit):
    manifest = json.loads(SAMPLE_FILE.read_text(encoding='utf-8'))
    selected = set(manifest['image_ids'])
    if manifest['seed'] != 45 or len(selected) != SAMPLE_COUNT:
        raise ValueError(f'Expected the FastV seed-45 list of 1000 images: {SAMPLE_FILE}')

    rows = []
    seen = set()
    columns = ['id', 'image_open_images_id', 'media', 'answer']
    for shard in sorted(DATA_DIR.glob('validation-*.parquet')):
        for batch in pq.ParquetFile(shard).iter_batches(batch_size=16, columns=columns):
            for row in batch.to_pylist():
                image_id = row['id']
                if image_id not in selected:
                    continue
                if image_id in seen or len(row['media']) != 1 or len(row['answer']) != 10:
                    raise ValueError(f'Unexpected NoCaps row: {image_id}')
                seen.add(image_id)
                rows.append(row)
                if limit < SAMPLE_COUNT and len(rows) == limit:
                    return rows
    if seen != selected:
        raise ValueError(f'Expected {limit} NoCaps images, found {len(rows)}')
    return rows


def score_captions(results):
    # Use FastV's installed scorer and existing evaluation function.
    scorer = (
        'import json, sys\n'
        'sys.path.insert(0, "experiments")\n'
        'from nocaps_first5 import score_captions\n'
        'rows = json.load(sys.stdin)\n'
        'score = score_captions(rows)\n'
        'print(json.dumps([score, rows]))\n'
    )
    env = os.environ.copy()
    env['PYTHONPATH'] = os.pathsep.join(str(FASTV_DIR / folder) for folder in (
        'experiments', 'src/LLaVA', 'src/transformers/src'
    ))
    env['PYTHONNOUSERSITE'] = '1'
    result = subprocess.run(
        [str(FASTV_DIR / '.conda/bin/python'), '-B', '-c', scorer],
        cwd=FASTV_DIR,
        input=json.dumps(results),
        encoding='utf-8',
        stdout=subprocess.PIPE,
        check=True,
        env=env,
    )
    return json.loads(result.stdout.splitlines()[-1])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model-path', default=str(URP_DIR / 'models/llava-v1.5-7b'))
    parser.add_argument('--output-path', type=Path, required=True)
    parser.add_argument('--test-size', type=int, help='Evaluate the first N of the 1000 selected images')
    parser.add_argument('--visual-token-num', type=int, choices=(576, 288, 144, 58, 29), default=KEEP_TOKENS)
    parser.add_argument('--important-ratio', type=float, default=IMPORTANT_RATIO)
    args = parser.parse_args()
    limit = SAMPLE_COUNT if args.test_size is None else args.test_size
    if not WARMUP_COUNT <= limit <= SAMPLE_COUNT:
        parser.error('--test-size must be between 5 and 1000')
    if not 0 <= args.important_ratio <= 1:
        parser.error('--important-ratio must be between 0 and 1')
    model_name = get_model_name_from_path(args.model_path)
    if model_name not in {'llava-v1.5-7b', 'llava-v1.5-13b'}:
        parser.error('--model-path must point to llava-v1.5-7b or llava-v1.5-13b')
    if torch.cuda.device_count() != 1:
        parser.error('Set CUDA_VISIBLE_DEVICES to one GPU for comparable timing and memory measurements')

    output_path = args.output_path
    timing_path = Path(str(output_path) + '.timing.json')
    partial_path = Path(str(output_path) + '.partial.jsonl')
    if output_path.exists() or timing_path.exists() or partial_path.exists():
        parser.error('Output already exists. Choose a new output path.')

    rows = load_samples(limit)
    disable_torch_init()
    tokenizer, model, processor, _ = load_pretrained_model(
        args.model_path, None, model_name, load_4bit=True,
        visual_token_num=args.visual_token_num, important_ratio=args.important_ratio,
    )
    model.eval()

    image_marker = DEFAULT_IMAGE_TOKEN
    if model.config.mm_use_im_start_end:
        image_marker = DEFAULT_IM_START_TOKEN + image_marker + DEFAULT_IM_END_TOKEN
    conv = conv_templates['llava_v1'].copy()
    conv.append_message(conv.roles[0], image_marker + '\n' + PROMPT)
    conv.append_message(conv.roles[1], None)
    input_ids = tokenizer_image_token(
        conv.get_prompt(), tokenizer, IMAGE_TOKEN_INDEX, return_tensors='pt'
    ).unsqueeze(0).to(model.device)
    positions = (input_ids[0] == IMAGE_TOKEN_INDEX).nonzero(as_tuple=True)[0]
    image_count = model.get_vision_tower().num_patches
    if positions.numel() != 1 or image_count != 576:
        raise ValueError('Expected one image placeholder and 576 original image tokens')
    stop = conv.sep2 if conv.sep_style == SeparatorStyle.TWO else conv.sep
    image_args = SimpleNamespace(image_aspect_ratio='pad')

    def infer(row, measure):
        with Image.open(io.BytesIO(row['media'][0]['bytes'])) as image:
            tensor = process_images([image.convert('RGB')], processor, image_args)
        tensor = tensor.to(model.device, dtype=torch.float16)
        # Generation from embeddings returns only the generated token IDs.
        stopping = KeywordsStoppingCriteria([stop], tokenizer, input_ids[:, :0])
        if measure:
            torch.cuda.synchronize()
            torch.cuda.reset_peak_memory_stats()
            start = time.perf_counter()
        with torch.inference_mode():
            output, token_count = model.generate(
                input_ids, images=tensor, do_sample=False, max_new_tokens=64,
                use_cache=True, output_attentions=False,
                return_dict_in_generate=False, stopping_criteria=[stopping],
            )
        measurement = None
        if measure:
            torch.cuda.synchronize()
            measurement = {
                'image_id': row['id'],
                'generate_seconds': time.perf_counter() - start,
                'peak_allocated_mib': torch.cuda.max_memory_allocated() / 1024**2,
            }
        if token_count != args.visual_token_num:
            raise RuntimeError(f'Image {row["id"]}: expected {args.visual_token_num} tokens, got {token_count}')
        caption = tokenizer.decode(output[0], skip_special_tokens=True).strip()
        if caption.endswith(stop):
            caption = caption[:-len(stop)].strip()
        if not caption:
            raise RuntimeError(f'Empty caption for image {row["id"]}')
        return caption, output.shape[1], measurement

    print(f'Warmup: first {WARMUP_COUNT} selected images', flush=True)
    for row in rows[:WARMUP_COUNT]:
        infer(row, False)

    results, measurements = [], []
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with partial_path.open('x', encoding='utf-8') as partial:
        for row in tqdm(rows, desc='VisPruner', unit='image'):
            caption, generated_count, measurement = infer(row, True)
            result = {
                'image_id': row['id'], 'open_images_id': row['image_open_images_id'],
                'prediction': caption, 'references': row['answer'],
                'visual_token_num': args.visual_token_num, 'generated_token_count': generated_count,
            }
            results.append(result)
            measurements.append(measurement)
            partial.write(json.dumps({'result': result, 'measurement': measurement}, ensure_ascii=False) + '\n')
            partial.flush()

    score, results = score_captions(results)
    times = [row['generate_seconds'] for row in measurements]
    if args.important_ratio != 0.5:
        experiment = 'A2'
    elif args.visual_token_num != 288:
        experiment = 'A1'
    else:
        experiment = 'M3' if model_name.endswith('-7b') else 'M4'
    settings = {
        'experiment': experiment,
        'mode': 'vispruner', 'model_path': str(Path(args.model_path).resolve()),
        'seed': 45, 'sample_count': len(rows),
        'subset': 'seed45_1000' if limit == SAMPLE_COUNT else 'smoke_test',
        'prompt': PROMPT, 'max_new_tokens': 64,
        'load_4bit': True, 'use_cache': True, 'do_sample': False,
        'output_attentions': False, 'return_dict_in_generate': False,
        'image_token_start': positions.item(), 'image_token_count': image_count,
        'vispruner': {'keep_tokens': args.visual_token_num, 'important_ratio': args.important_ratio},
        'gpu': torch.cuda.get_device_name(0),
        'cuda_visible_devices': os.environ.get('CUDA_VISIBLE_DEVICES'),
        'torch_version': torch.__version__,
    }
    report = {**settings, 'cider': score, 'cider_x100': score * 100, 'samples': results}
    timing = {
        **settings, 'warmup_samples': WARMUP_COUNT, 'measured_samples': len(measurements),
        'timing_scope': 'CUDA-synchronized model.generate, includes image encoder; excludes preprocessing, loading and tokenization',
        'mean_seconds': statistics.mean(times), 'median_seconds': statistics.median(times),
        'min_seconds': min(times), 'max_seconds': max(times),
        'max_peak_allocated_mib': max(row['peak_allocated_mib'] for row in measurements),
        'measurements': measurements,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    for path, data in ((output_path, report), (timing_path, timing)):
        with path.open('x', encoding='utf-8') as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.write('\n')
    print(f"CIDEr={score * 100:.2f}, mean={timing['mean_seconds']:.4f}s, peak={timing['max_peak_allocated_mib']:.2f} MiB")
    print(f'Results: {output_path} and {timing_path}')


if __name__ == '__main__':
    main()
