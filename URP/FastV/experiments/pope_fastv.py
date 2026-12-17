"""FastV in-place POPE inference and its unpruned reference."""
from contextlib import contextmanager
from types import MethodType, SimpleNamespace

from a3_random_selector import install_random_selector
from pope_eval import PATCHES, main


method = "fastv"
use_cache = False
load_options = {}


def configure(model, case):
    model.config.use_fast_v = case.strategy != "baseline"
    model.config.fast_v_inplace = True
    model.config.fast_v_image_token_length = PATCHES
    model.config.fast_v_attention_rank = case.keep
    model.config.fast_v_agg_layer = case.layer


def set_image_position(model, case, image_start):
    model.config.fast_v_sys_length = image_start
    model.get_model().reset_fastv()


def generate(model, input_ids, images, image_size, case):
    sequences = model.generate(
        input_ids, images=images, use_cache=use_cache,
        do_sample=False, num_beams=1, max_new_tokens=1,
        output_attentions=case.strategy != "baseline", output_scores=False,
        return_dict_in_generate=False,
    )
    return sequences[:, input_ids.shape[1]:]


@contextmanager
def selection(model, case):
    from transformers.models.llama.modeling_llama import LlamaModel

    decoder = model.get_model()
    original_class_forward = LlamaModel.forward
    try:
        state = install_random_selector(case.seed)
        patched_forward = MethodType(LlamaModel.forward, decoder)
    finally:
        LlamaModel.forward = original_class_forward

    # Accelerate may have bound the original forward to this instance during loading.
    original_forward = decoder.forward
    hook = getattr(decoder, "_hf_hook", None)

    def forward(*args, **kwargs):
        if hook is None:
            return patched_forward(*args, **kwargs)
        args, kwargs = hook.pre_forward(decoder, *args, **kwargs)
        result = patched_forward(*args, **kwargs)
        return hook.post_forward(decoder, result)

    decoder.forward = forward
    try:
        yield state
    finally:
        decoder.forward = original_forward


def smoke_cases(model_size):
    def case(keep, layer=2, strategy="original", seed=None):
        return SimpleNamespace(keep=keep, layer=layer, strategy=strategy, seed=seed, important_ratio=0.5)

    yield "baseline_keep576", case(576, strategy="baseline")
    yield "keep288", case(288)
    if model_size == "7b":
        for keep in (64, 144, 58, 29):
            yield f"keep{keep}", case(keep)
        for layer in (1, 3, 5):
            yield f"k{layer}_keep288", case(288, layer=layer)
        yield "random_keep288_seed1", case(288, strategy="random", seed=1)


if __name__ == "__main__":
    import sys
    main(sys.modules[__name__])
