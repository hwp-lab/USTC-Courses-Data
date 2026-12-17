"""Fetch only the pinned upstream trees used by the experiment entry points."""
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def prepare(repo):
    info = json.loads((repo / "src/upstream.json").read_text())
    paths = ["src/transformers", "src/LLaVA", "src/FastV/inference"] if repo.name == "FastV" else ["llava"]
    for name in paths:
        if (repo / name).exists():
            raise FileExistsError(f"Refusing to replace {repo / name}")
    with tempfile.TemporaryDirectory(dir=repo) as tmp:
        def git(*args):
            subprocess.run(["git", *args], cwd=tmp, check=True)
        git("init", "-q")
        git("config", "core.autocrlf", "false")
        git("remote", "add", "origin", info["repository"])
        git("fetch", "--depth=1", "--filter=blob:none", "origin", info["commit"])
        git("checkout", "FETCH_HEAD", "--", *paths)
        for name, checksum in info["sha256"].items():
            file = Path(tmp) / name
            if hashlib.sha256(file.read_bytes()).hexdigest() != checksum:
                raise ValueError(f"Unexpected upstream content in {name}")
            if name.endswith("/inference_aokvqa.py"):
                # The upstream example has a machine-specific default for a required option.
                import re
                source = file.read_text(encoding="utf-8")
                source = re.sub(r'(--model-path.*?required=True, )default="[^"]+"', r'\1default=None', source)
                file.write_text(source, encoding="utf-8")
        git("apply", "--check", str(repo / "src/changes.patch"))
        git("apply", str(repo / "src/changes.patch"))
        for name in paths:
            dest = repo / name
            dest.parent.mkdir(exist_ok=True, parents=True)
            shutil.move(str(Path(tmp) / name), dest)
    for name in (".runtime/tmp", ".runtime/pip_cache", "hf_cache"):
        (repo.parent / name).mkdir(exist_ok=True, parents=True)
    print(repo.name, info["commit"])


if __name__ == "__main__":
    prepare(Path(sys.argv[1]).resolve())
