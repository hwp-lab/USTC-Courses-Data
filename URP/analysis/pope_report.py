"""Summarize completed POPE rounds without importing the model stacks."""
import csv
import json
from pathlib import Path
from statistics import mean, stdev
import sys


URP = Path(__file__).resolve().parents[1]
REPOS = ("FastV", "FasterVLM", "VisPruner")
SPLITS = ("random", "popular", "adversarial")
FIELDS = [
    "method", "condition", "rounds", "kept_visual_tokens",
    "random_f1", "popular_f1", "adversarial_f1", "mean_f1",
    "mean_f1_stddev", "random_fpr", "random_fnr", "popular_fpr", "popular_fnr",
    "adversarial_fpr", "adversarial_fnr", "mean_seconds", "mean_seconds_stddev", "median_seconds",
    "peak_mib", "peak_mib_stddev", "invalid_answers", "result_dir",
]


def archived_group(repo, group):
    """Find the archived first round from the original M1, M2, or A1 batch."""
    phase_root = group.parent.name
    if phase_root == "pope_a4_llava7b_fp16_20261113_140712":
        if group.name == "keep64":
            strategy = "important-diversity" if repo == "VisPruner" else "attention"
        elif repo == "VisPruner" and group.name == "important_only_keep64":
            strategy = "important"
        elif repo == "VisPruner" and group.name == "important_random_keep64":
            strategy = "important-random"
        else:
            return group
        archived = group.parent.parent / "A4" / f"A4-{repo}-{strategy}-64-pope"
        return archived if any(archived.glob("*/summary.json")) else group
    if phase_root == "pope_a2_llava7b_fp16_20261113_140712":
        if repo == "FastV" and group.name in ("k1_keep288", "k3_keep288", "k5_keep288"):
            experiment, parameter = "A2", "K" + group.name[1]
        elif repo == "VisPruner" and group.name in ("r0.25_keep288", "r0.75_keep288", "keep64", "important_only_keep64", "important_random_keep64"):
            experiment, parameter = "A3", group.name.split("_")[0]
        else:
            return group
        archived = group.parent.parent / experiment / f"{experiment}-{repo}-{parameter}-288-pope"
        return archived if (archived / "round1" / "summary.json").is_file() else group
    if phase_root == "pope_a3_llava7b_fp16_20261113_140712" and group.name == "random_keep288":
        archived = group.parent.parent / "A1" / f"A1-{repo}-288-pope"
        if all((archived / f"seed{seed}" / "summary.json").is_file() for seed in (1, 2, 3)):
            return archived
        return group
    condition = group.name
    if phase_root in (
        "pope_m1_llava7b_fp16_20261113_140712",
        "pope_m2_llava13b_fp16_20261113_140712",
    ):
        if condition != "keep288" and (condition != "baseline_keep576" or repo != "FastV"):
            return group
    elif phase_root == "pope_a1_llava7b_fp16_20261113_140712":
        if condition not in ("keep144", "keep58", "keep29"):
            return group
    else:
        return group

    strategy = "Baseline" if condition == "baseline_keep576" else repo
    tokens = condition.split("keep")[-1]
    experiment = "M2" if phase_root == "pope_m2_llava13b_fp16_20261113_140712" else "M1"
    archived = group.parent.parent / experiment / f"{experiment}-{strategy}-{tokens}-pope"
    return archived if (archived / "round1" / "summary.json").is_file() else group


def summarize(method, group, first_round_only):
    condition = group.name
    group = archived_group(method, group)
    if first_round_only:
        paths = [group / "round1" / "summary.json"]
    else:
        paths = sorted(group.glob("*/summary.json"))
    rounds = [json.loads(path.read_text(encoding="utf-8")) for path in paths]
    if not rounds or any(row["samples"] != 8910 for row in rounds):
        raise RuntimeError(f"Expected complete POPE rounds: {group}")

    f1 = [row["quality"]["mean_f1_x100"] for row in rounds]
    seconds = [row["mean_seconds"] for row in rounds]
    peaks = [row["max_peak_allocated_mib"] for row in rounds]
    rates = {}
    for split in SPLITS:
        groups = [row["quality"]["splits"][split] for row in rounds]
        rates[f"{split}_fpr"] = mean(100 * group["fp"] / (group["fp"] + group["tn"]) for group in groups)
        rates[f"{split}_fnr"] = mean(100 * group["fn"] / (group["fn"] + group["tp"]) for group in groups)
    return {
        **rates,
        "method": method, "condition": condition, "rounds": len(rounds),
        "kept_visual_tokens": rounds[0]["kept_visual_tokens"],
        **{f"{split}_f1": mean(row["quality"]["splits"][split]["f1_x100"] for row in rounds)
           for split in SPLITS},
        "mean_f1": mean(f1), "mean_f1_stddev": stdev(f1) if len(f1) > 1 else "",
        "mean_seconds": mean(seconds), "mean_seconds_stddev": stdev(seconds) if len(seconds) > 1 else "",
        "median_seconds": mean(row["median_seconds"] for row in rounds),
        "peak_mib": mean(peaks), "peak_mib_stddev": stdev(peaks) if len(peaks) > 1 else "",
        "invalid_answers": mean(row["quality"]["invalid_answers"] for row in rounds),
        "result_dir": str(group),
    }


def write_table(path, rows):
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS, delimiter="\t")
        writer.writeheader()
        writer.writerows(rows)


def main():
    phase, size, stamp = sys.argv[1:]
    master = URP / "FastV" / "experiments" / "results" / f"pope_m1_a4_m2_a1_a3_fp16_{stamp}"

    def phase_rows(selected_phase, selected_size, condition=None):
        rows = []
        for repo in REPOS:
            root = URP / repo / "experiments" / "results" / f"pope_{selected_phase}_llava{selected_size}_fp16_{stamp}"
            if not root.exists() and selected_phase == "a2" and repo == "FasterVLM":
                continue
            groups = {path for path in root.iterdir() if path.is_dir()}
            candidates = ("baseline_keep576", "keep288", "keep144", "keep58", "keep29", "random_keep288", "k1_keep288", "k3_keep288", "k5_keep288", "r0.25_keep288", "r0.75_keep288", "keep64", "important_only_keep64", "important_random_keep64")
            for name in candidates:
                group = root / name
                if archived_group(repo, group) != group:
                    groups.add(group)
            groups = sorted(path for path in groups if condition is None or condition == path.name)
            selected = [summarize(repo, group, selected_phase in ("m1", "m2")) for group in groups]
            if selected_phase == phase:
                write_table(root / "summary.tsv", selected)
            rows.extend(selected)
        return rows

    rows = phase_rows(phase, size)
    if phase in ("a4", "a1"):
        rows = phase_rows("m1", "7b", "baseline_keep576") + rows
    if phase in ("a1", "a2", "a3"):
        rows = phase_rows("m1", "7b", "keep288") + rows
    write_table(master / f"{phase}_comparison.tsv", rows)
    if phase == "a4":
        vispruner = {row["condition"]: row for row in rows if row["method"] == "VisPruner"}
        complete = vispruner["keep64"]
        with (master / "a4_diversity_deltas.tsv").open("x", encoding="utf-8") as stream:
            keys = [f"{split}_{metric}" for metric in ("f1", "fpr", "fnr") for split in SPLITS] + ["mean_f1"]
            stream.write("control\t" + "\t".join(f"delta_{key}" for key in keys) + "\n")
            for name in ("important_only_keep64", "important_random_keep64"):
                control = vispruner[name]
                differences = [f"{complete[key] - control[key]:.6f}" for key in keys]
                stream.write(name + "\t" + "\t".join(differences) + "\n")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--archived-round"]:
        repo, output = sys.argv[2:]
        output = Path(output)
        archived = archived_group(repo, output.parent)
        if archived == output.parent or output.name not in ("round1", "seed1", "seed2", "seed3"):
            sys.exit(1)
        print(archived / output.name)
    else:
        main()
