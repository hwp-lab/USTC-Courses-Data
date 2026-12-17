"""Process-local FastV random selector; never modifies the installed source."""
import ast
import inspect
import textwrap

import torch
from transformers.models.llama import modeling_llama


def install_random_selector(seed):
    original = inspect.unwrap(modeling_llama.LlamaModel.forward)
    source = textwrap.dedent(inspect.getsource(original))
    tree = ast.parse(source)
    function = tree.body[0]
    if not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
        raise RuntimeError('Unexpected LlamaModel.forward source')
    function.decorator_list = []
    expression = 'last_layer_attention_avg_last_tok_image.topk(ATTENTION_RANK).indices + SYS_LENGTH'
    replacement = '_a3_random_select(IMAGE_TOKEN_LENGTH, ATTENTION_RANK, SYS_LENGTH, device, seq_length_with_past)'
    matches = [n for n in ast.walk(function) if isinstance(n, ast.BinOp) and ast.unparse(n) == expression]
    if len(matches) != 2:
        raise RuntimeError(f'Unexpected source: found {len(matches)} matching token selectors, expected 2')
    # Only the inplace branch has this exact assignment before the attention-mask branch.
    target = min(matches, key=lambda n: n.lineno)
    new_node = ast.copy_location(ast.parse(replacement, mode='eval').body, target)
    class Replace(ast.NodeTransformer):
        def visit(self, node):
            return new_node if node is target else super().visit(node)
    tree = ast.fix_missing_locations(Replace().visit(tree))
    generator = torch.Generator(device='cpu').manual_seed(seed)
    state = {'calls': 0, 'first_indices': None}
    def select(length, rank, start, device, seq_length):
        if not (0 <= start and 0 < rank <= length and start + length <= seq_length):
            raise ValueError('Invalid image token range or retain count')
        chosen = torch.randperm(length, generator=generator)[:rank].to(device) + start
        state['calls'] += 1
        if state['first_indices'] is None:
            state['first_indices'] = chosen.cpu().tolist()
            print(f'A3 random selection: seed={seed}, range=[{start}, {start+length}), retained={rank}', flush=True)
        return chosen
    namespace = dict(original.__globals__)
    namespace['_a3_random_select'] = select
    exec(compile(tree, '<a3_process_local_llama_forward>', 'exec'), namespace)
    modeling_llama.LlamaModel.forward = namespace['forward']
    return state
