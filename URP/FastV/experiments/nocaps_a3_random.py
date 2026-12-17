"""Run NoCaps A3 random token selection."""
import argparse, json, runpy, sys
from pathlib import Path
from a3_random_selector import install_random_selector

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--model-path", required=True)
    p.add_argument("--output-path", required=True)
    p.add_argument("--seed", type=int, required=True)
    p.add_argument("--test-size", type=int)
    a = p.parse_args()
    root = Path(__file__).resolve().parents[1]
    if Path.cwd().resolve() != root:
        p.error("Run from FastV root")
    output = Path(a.output_path)
    meta = Path(str(output) + ".a3.json")
    if any(x.exists() for x in (output, Path(str(output) + ".timing.json"), meta)):
        p.error("Output already exists")
    state = install_random_selector(a.seed)
    script = root / "experiments" / "nocaps_seed45_inplace_timing.py"
    sys.argv = [str(script), "--model-path", a.model_path, "--mode", "fastv", "--output-path", str(output)]
    if a.test_size is not None:
        sys.argv += ["--test-size", str(a.test_size)]
    runpy.run_path(str(script), run_name="__main__")
    if state["calls"] == 0:
        raise RuntimeError("Random selector was never called; results are invalid")
    with meta.open("x", encoding="utf-8") as f:
        json.dump({"strategy": "random", "selection_seed": a.seed, "dataset_seed": 45,
                   "layer": 2, "retained_tokens": 288, "image_tokens": 576,
                   "selection_calls": state["calls"], "first_selected_indices": state["first_indices"]}, f, indent=2)
    print("A3 metadata:", meta, "selection calls:", state["calls"], flush=True)

if __name__ == "__main__":
    main()
