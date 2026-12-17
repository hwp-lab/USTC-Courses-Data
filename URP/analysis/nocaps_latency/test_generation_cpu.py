"""Use the actual installed GenerationMixin with a tiny CPU Llama and forced EOS."""
import copy
import json
import torch
from transformers import LlamaConfig, LlamaForCausalLM, LogitsProcessor, LogitsProcessorList
from worker import install_generation_config


class AlwaysEOS(LogitsProcessor):
    def __call__(self, ids, scores):
        scores.fill_(-float("inf"))
        scores[:, 2] = 0
        return scores


torch.manual_seed(1)
model = LlamaForCausalLM(LlamaConfig(vocab_size=8, hidden_size=16, intermediate_size=32,
                                    num_hidden_layers=1, num_attention_heads=2,
                                    bos_token_id=1, eos_token_id=2, pad_token_id=0)).eval()
embeds = model.get_input_embeddings()(torch.tensor([[1, 4, 5]]))
natural = copy.deepcopy(model.generation_config)
natural.max_new_tokens = 64
natural.do_sample = False
fixed = copy.deepcopy(natural)
fixed.eos_token_id = fixed.forced_eos_token_id = None
fixed.min_new_tokens = fixed.max_new_tokens = 32
with torch.inference_mode():
    a = model.generate(inputs_embeds=embeds, generation_config=natural,
                       logits_processor=LogitsProcessorList([AlwaysEOS()]))
    before = model.generate(inputs_embeds=embeds, generation_config=fixed,
                            logits_processor=LogitsProcessorList([AlwaysEOS()]))
    install_generation_config(model, fixed)
    b = model.generate(inputs_embeds=embeds, generation_config=fixed,
                       logits_processor=LogitsProcessorList([AlwaysEOS()]))
assert a.shape[1] == 2 and a[0, 0].item() == 1
assert before.shape[1] == 2, "Expected installed 4.37.2 EOS fallback regression"
assert b.shape[1] == 33 and b[0, 0].item() == 1 and b[0, 1:].tolist() == [2] * 32
print(json.dumps({"natural_new_tokens": a.shape[1] - 1,
                  "old_eos_fallback_new_tokens": before.shape[1] - 1,
                  "fixed_new_tokens": b.shape[1] - 1, "status": "passed"}))
