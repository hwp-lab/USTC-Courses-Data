"""Evaluate uniform random visual-token selection with VisPruner's pipeline."""

import argparse
import json
import runpy
import sys
from pathlib import Path

import torch

from llava.model.llava_arch import LlavaMetaForCausalLM


MODEL = str(Path(__file__).resolve().parents[2] / "models/llava-v1.5-7b")
VISUAL_TOKENS = 576
WARMUP = 5


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset', choices=('aokvqa', 'nocaps'), required=True)
    parser.add_argument('--seed', type=int, required=True)
    parser.add_argument('--limit', type=int)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--keep-tokens', type=int, choices=(288, 144, 58, 29), default=288)
    args = parser.parse_args()

    maximum = 1145 if args.dataset == 'aokvqa' else 1000
    limit = maximum if args.limit is None else args.limit
    if not WARMUP <= limit <= maximum:
        parser.error(f'--limit must be between {WARMUP} and {maximum}')
    root = Path(__file__).resolve().parents[1]
    if Path.cwd().resolve() != root:
        parser.error(f'Run from {root}')
    if not 0 <= args.seed < 2**63:
        parser.error('--seed must be between 0 and 2**63 - 1')
    args.output_dir.mkdir(parents=True, exist_ok=False)

    generator = torch.Generator(device='cpu').manual_seed(args.seed)
    selections = []
    original = LlavaMetaForCausalLM.encode_images

    def random_encode_images(model, images):
        # Keep the same CLIP call and projection as the original method.
        # The selection itself is uniform over all image tokens.
        if model.get_model().get_vision_tower().dtype != torch.float16:
            raise RuntimeError('Expected FP16 vision encoder')
        features, _attentions = model.get_model().get_vision_tower()(
            images, output_attentions=True
        )
        batch_size, token_count, _ = features.shape
        if batch_size != 1 or token_count != VISUAL_TOKENS:
            raise RuntimeError(f'Expected 1 image and {VISUAL_TOKENS} tokens; got {tuple(features.shape)}')
        if model.get_visual_token_num() != args.keep_tokens:
            raise RuntimeError(f'Expected to retain {args.keep_tokens} tokens')
        indices = torch.randperm(token_count, generator=generator)[:args.keep_tokens]
        selections.append(indices)
        mask = torch.zeros((batch_size, token_count), dtype=torch.bool, device=features.device)
        mask[0, indices.to(features.device)] = True
        return model.get_model().mm_projector(features), mask

    LlavaMetaForCausalLM.encode_images = random_encode_images
    if args.dataset == 'aokvqa':
        script = root / 'experiments/m1_vispruner_aokvqa.py'
        report = args.output_dir / 'evaluation/summary.json'
        sys.argv = [
            str(script), '--model-path', MODEL, '--visual-token-num', str(args.keep_tokens),
            '--important-ratio', '0.5', '--limit', str(limit),
            '--output-dir', str(args.output_dir / 'evaluation'),
        ]
    else:
        script = root / 'experiments/m3_vispruner_nocaps.py'
        report = args.output_dir / 'vispruner.json'
        sys.argv = [
            str(script), '--model-path', MODEL, '--visual-token-num', str(args.keep_tokens),
            '--important-ratio', '0.5', '--test-size', str(limit),
            '--output-path', str(report),
        ]

    metadata = {
        'experiment': 'A1', 'dataset': args.dataset, 'selection_strategy': 'uniform_random',
        'selection_seed': args.seed, 'dataset_seed': 45 if args.dataset == 'nocaps' else None,
        'model_path': MODEL, 'visual_tokens': VISUAL_TOKENS, 'retained_tokens': args.keep_tokens,
        'warmup_samples': WARMUP, 'measured_samples': limit,
        'selection_implementation': 'random selection before projection, retaining the CLIP attention computation',
        'status': 'running',
    }
    trace_path = args.output_dir / 'a1_metadata.json'
    trace_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    try:
        runpy.run_path(str(script), run_name='__main__')
        if len(selections) != WARMUP + limit:
            raise RuntimeError(f'Expected {WARMUP + limit} selections, got {len(selections)}')
        paths = [report]
        if args.dataset == 'nocaps':
            paths.append(Path(str(report) + '.timing.json'))
        for path in paths:
            data = json.loads(path.read_text(encoding='utf-8'))
            data['experiment'] = 'A1'
            data['selection_strategy'] = 'uniform_random'
            data['selection_seed'] = args.seed
            if args.dataset == 'nocaps':
                data['vispruner']['important_ratio'] = None
            else:
                data['important_ratio'] = None
            path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        metadata['status'] = 'complete'
    except BaseException:
        metadata['status'] = 'failed'
        raise
    finally:
        LlavaMetaForCausalLM.encode_images = original
        metadata['selection_calls'] = len(selections)
        metadata['selections'] = [indices.tolist() for indices in selections]
        trace_path.write_text(json.dumps(metadata, ensure_ascii=False) + '\n', encoding='utf-8')

    print(f'A1 selection trace: {trace_path}', flush=True)


if __name__ == '__main__':
    main()
