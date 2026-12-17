"""Run A3 random FastV using the existing A-OKVQA inference implementation."""
import argparse
import json
import os
from pathlib import Path
import runpy
import sys

from a3_random_selector import install_random_selector

def main():
    p = argparse.ArgumentParser()
    p.add_argument('--model-path', required=True)
    p.add_argument('--output-path', required=True)
    p.add_argument('--seed', type=int, required=True)
    p.add_argument('--subset', choices=['first5', 'full'], default='first5')
    args = p.parse_args()
    root = Path(__file__).resolve().parents[1]
    if Path.cwd().resolve() != root:
        p.error(f'Run from {root}')
    output = Path(args.output_path)
    metadata = Path(str(output) + '.a3.json')
    timing = Path(str(output) + '.timing.json')
    if any(path.exists() for path in (output, metadata, timing)):
        p.error('Output or sidecar already exists; choose a new output path')
    if not output.parent.is_dir():
        p.error('Output directory does not exist')
    script = root / 'experiments' / ('aokvqa_first5.py' if args.subset == 'first5' else 'aokvqa_full_timing.py')
    state = install_random_selector(args.seed)
    sys.argv = [str(script), '--model-path', args.model_path, '--output-path', str(output),
                '--use-fast-v', '--fast-v-inplace', '--fast-v-sys-length', '35',
                '--fast-v-image-token-length', '576', '--fast-v-attention-rank', '288',
                '--fast-v-agg-layer', '2']
    runpy.run_path(str(script), run_name='__main__')
    if state['calls'] == 0:
        raise RuntimeError('Random selector was never called; output must not be treated as A3')
    with metadata.open('x', encoding='utf-8') as f:
        json.dump({'strategy': 'random', 'seed': args.seed, 'model_path': args.model_path,
                   'subset': args.subset, 'sys_length': 35, 'image_token_length': 576,
                   'retained_tokens': 288, 'agg_layer': 2, 'selection_calls': state['calls'],
                   'first_selected_indices': state['first_indices'],
                   'warmup_samples': 5 if args.subset == 'full' else 0}, f, indent=2)
    print(f'A3 metadata: {metadata}', flush=True)

if __name__ == '__main__':
    main()
