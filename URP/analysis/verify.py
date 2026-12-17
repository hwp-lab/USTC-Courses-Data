"""Read-only verification of the archive, commands and displayed metrics. No GPU imports."""
from collections import Counter
from pathlib import Path
import csv
import math
import re

from metrics import ROOT, METHODS, TASKS, collect, load, numbers
from run import LIMIT, command

F1 = ["random", "popular", "adversarial", "score"]
TIME = ["mean", "median", "peak"]


def verify_tables(groups):
    """Check the extra A1 seeds and M2 runs at full precision."""
    fields = dict(quality="score", median_seconds="median", mean_seconds="mean",
                  max_peak_allocated_mib="peak", random_f1="random",
                  popular_f1="popular", adversarial_f1="adversarial")
    count = 0
    for tsv in (ROOT / "analysis/tables").glob("*.tsv"):
        stage = tsv.name[:2]
        with tsv.open(encoding="utf-8") as stream:
            for row in csv.DictReader(stream, delimiter="\t"):
                method = row["method"]
                task, keep = row["dataset"], int(row["keep_tokens"])
                if "seed" in row:
                    case = f"{stage}-{method}-{keep}-{task}"
                    directory = ROOT / method / "results" / stage / case
                    record = load(directory / ("seed" + row["seed"]) / "metrics.json")
                    expected = numbers(record)
                else:
                    expected = groups[stage, method, task, keep, ""]
                for field, key in fields.items():
                    if row.get(field):
                        assert math.isclose(float(row[field]), expected[key], abs_tol=1e-7), (
                            tsv.name, method, task, keep, field)
                        count += 1
    assert count == 630
    print(f"Checked {count} values in the cross-method A1 and M2 tables")


def verify():
    groups = collect()
    verify_tables(groups)
    plans = Counter()
    seen = set()
    for method in METHODS:
        repo = ROOT / method
        for manifest in repo.glob("experiments/*/runs.json"):
            stage = manifest.parent.name
            for cfg in load(manifest):
                p = repo / "results" / stage / cfg["case"] / cfg["run"] / "metrics.json"
                assert p not in seen and load(p)["configuration"] == cfg, p
                seen.add(p)
                plans[stage] += 1
                args = command(repo, cfg, Path("example"))
                source = repo / "experiments" / args[0]
                code = source.read_text(encoding="utf-8")
                if args[0].startswith("pope_"):
                    code += (source.parent / "pope_eval.py").read_text(encoding="utf-8")
                for arg in args:
                    if arg.startswith("--"):
                        assert arg in code, (source, arg)
                if "--limit" in args:
                    assert int(args[args.index("--limit") + 1]) == LIMIT[cfg["dataset"]], p
                if args[0].startswith(("m1", "m2")) and cfg["dataset"] == "aokvqa":
                    assert "--limit" in args, p
                rec = load(p)
                if cfg["dataset"] == "pope":
                    q = rec["summary"]["quality"]
                    for split in q["splits"].values():
                        tp, fp, tn, fn = (split[key] for key in ("tp", "fp", "tn", "fn"))
                        assert tp + fp + tn + fn == split["samples"], p
                        assert math.isclose(200 * tp / (2 * tp + fp + fn), split["f1_x100"]), p
                    assert math.isclose(sum(x["f1_x100"] for x in q["splits"].values()) / 3,
                                        numbers(rec)["score"]), p
    assert seen == set(ROOT.glob("*/results/*/*/*/metrics.json"))
    assert plans == dict(M1=53, M2=53, A1=108, A2=9, A3=6, A4=21), plans
    print(f"{len(seen)} runs, {len(groups)} configurations", dict(plans))

    for md in ROOT.rglob("*.md"):
        if md.parent not in {ROOT, *(ROOT / name for name in METHODS),
                             ROOT / "analysis/nocaps_latency", ROOT / "analysis/tables"}:
            continue
        for target in re.findall(r"\]\(([^)]+)\)", md.read_text(encoding="utf-8")):
            if not target.startswith(("https://", "http://", "#")):
                p = (md.parent / target.split("#")[0]).resolve()
                assert p.is_relative_to(ROOT.resolve()) and p.exists(), (md, target)

    checks, errors = 0, []
    def check(actual, fields, texts, label):
        nonlocal checks
        assert len(fields) == len(texts), label
        for key, text in zip(fields, texts):
            n = len(text.partition(".")[2])
            if abs(actual[key] - float(text)) > 0.50001 * 10 ** -n:
                errors.append((label, key, text, actual[key]))
            checks += 1

    heading = ""
    for i, line in enumerate((ROOT / "results.md").read_text(encoding="utf-8").splitlines(), 1):
        if line.startswith("#"):
            heading = line
        if not line.startswith("|"):
            continue
        cells = [v.strip() for v in line.strip("|").split("|")]
        links = re.findall(r"\]\(([^)]+)\)", line)
        data = re.findall(r"\x60([\d./]+)\x60", line)
        if len(data) == 3:
            if cells[0].isdigit():
                keep = int(cells[0])
                method = cells[1].split("（")[0]
                stage = "A1" if "随机均值" in cells[1] else ("M2" if "M2" in heading else "M1")
                fields = TIME if data[0].count("/") == 2 else ["score", "median"]
                tag = ""
            else:
                keep = 288
                layer = cells[0].startswith("K=")
                method = "FastV" if layer else "VisPruner"
                tag = cells[0].split("=")[1]
                stage = "A2" if layer else "A3"
                if tag in ("2", "0.50"):
                    stage, tag = "M1", ""
                fields = ["score", "mean"] if "质量" in heading else ["median", "peak"]
            for task, item in zip(TASKS, data):
                check(groups[stage, method, task, keep, tag], fields, item.split("/"), (i, task))
        elif len(cells) == 10 and cells[2].isdigit() and cells[3] in METHODS:
            stage, keep = cells[0][:2], int(cells[2])
            tag = re.search(r"[\d.]+", cells[4])[0] if stage in ("A2", "A3") else ""
            check(groups[stage, cells[3], "pope", keep, tag], F1, cells[6:], i)
        elif links and len(cells) in (9, 12, 13) and links[-1].endswith("/metrics.json"):
            fields = (["score"] if len(cells) == 9 else F1) + TIME
            check(numbers(load(ROOT / links[-1])), fields, cells[-len(fields)-1:-1], i)
        elif len(cells) == 12 and cells[0] in METHODS and cells[3].isdigit():
            key = ("M1", "FastV", "pope", 576, "") if cells[2] == "576" else (
                "A4", cells[0], "pope", int(cells[2]), cells[1])
            check(groups[key], F1 + TIME, cells[4:11], i)
    with (ROOT / "analysis/nocaps_latency/rounds.csv").open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
        assert len(rows) == len({(r["method"], r["keep"], r["mode"], r["round"]) for r in rows}) == 36
    print(f"Checked {checks} values against results.md, {len(errors)} discrepancies")
    if errors:
        raise ValueError(errors[:12])


if __name__ == "__main__":
    verify()
