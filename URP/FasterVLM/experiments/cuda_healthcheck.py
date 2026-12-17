"""Use the shared experiment driver with this method's paths."""
from pathlib import Path
from runpy import run_path

if __name__ == "__main__":
    repo = Path(__file__).resolve().parents[1]
    run_path(str(repo.parent / "analysis" / Path(__file__).name),
             init_globals={"METHOD_ROOT": repo}, run_name="__main__")
