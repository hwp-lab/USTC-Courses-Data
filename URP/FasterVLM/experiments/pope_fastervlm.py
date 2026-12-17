"""FasterVLM POPE inference."""
from types import SimpleNamespace

from pope_eval import main, random_selection


method = "fastervlm"
use_cache = True
load_options = {"visual_token_num": 288}


def configure(model, case):
    model.visual_token_num = case.keep


def set_image_position(model, case, image_start):
    pass


def generate(model, input_ids, images, image_size, case):
    sequences, reported_tokens, _ = model.generate(
        input_ids, images=images, image_sizes=[image_size], use_cache=use_cache,
        do_sample=False, num_beams=1, max_new_tokens=1,
        output_attentions=False, output_scores=False, return_dict_in_generate=False,
    )
    if int(reported_tokens) != case.keep:
        raise RuntimeError(f"Expected {case.keep} visual tokens, got {reported_tokens}")
    # Generation from inputs_embeds prepends a dummy BOS in this Transformers version.
    if sequences.shape != (1, 2):
        raise RuntimeError(f"Expected BOS and one generated token, got {sequences.shape}")
    return sequences[:, 1:]


def selection(model, case):
    return random_selection(method, case)


def smoke_cases(model_size):
    def case(keep, ratio=0.5, strategy="original", seed=None):
        return SimpleNamespace(keep=keep, layer=2, strategy=strategy, seed=seed, important_ratio=ratio)

    yield "keep288", case(288)
    if model_size == "7b":
        for keep in (64, 144, 58, 29):
            yield f"keep{keep}", case(keep)
        yield "random_keep288_seed1", case(288, strategy="random", seed=1)


if __name__ == "__main__":
    import sys
    main(sys.modules[__name__])
