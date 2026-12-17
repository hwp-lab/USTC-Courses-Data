"""Regenerate all result figures from the archived round-level JSONs."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from metrics import ROOT, METHODS, TASKS, BUDGETS, collect

OUT = ROOT / "images"
COLORS = ["#285A9F", "#C25818", "#00806C"]
MARKS = ["o", "s", "^"]
NAMES = ["A-OKVQA", "NoCaps", "POPE"]
UNITS = ["Accuracy (%)", "CIDEr × 100", "Mean F1 × 100"]
DATA = collect()
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 11,
                     "axes.spines.top": False, "axes.spines.right": False,
                     "axes.edgecolor": "#9AA8B4", "text.color": "#132B43",
                     "xtick.color": "#42566A", "ytick.color": "#42566A",
                     "axes.labelcolor": "#293D52", "axes.titlecolor": "#142E47"})


def series(ax, idx, values):
    ax.plot(range(len(values)), values, marker=MARKS[idx], color=COLORS[idx], lw=2.15,
            ms=6.6, markeredgecolor="white", markeredgewidth=0.8, label=METHODS[idx])


def style(ax, labels, ylabel):
    ax.set_xticks(range(len(labels)), labels)
    ax.set_xlabel("Visual tokens retained", labelpad=5)
    ax.set_ylabel(ylabel)
    ax.grid(axis="y", color="#DDE4EB", lw=.8)
    ax.set_axisbelow(True)
    ax.tick_params(length=3)
    ax.margins(x=.07, y=.12)


def finish(fig, axs, name, baseline=None):
    handles = list(axs.flat[0].get_legend_handles_labels()[0])
    if baseline:
        handles.append(Line2D([], [], color="#697784", ls="--", lw=1.2, label=baseline))
    fig.legend(handles=handles, loc="upper center", ncol=len(handles), frameon=False,
               bbox_to_anchor=(.5, .995), columnspacing=2.2)
    fig.tight_layout(rect=(0, 0, 1, 1 - .48 / fig.get_figheight()), w_pad=1.7, h_pad=2)
    OUT.mkdir(exist_ok=True)
    fig.savefig(OUT / name, dpi=190, facecolor="white", bbox_inches="tight", pad_inches=.16)
    plt.close(fig)


def main_figure(mode):
    fig, axs = plt.subplots(2, 3, figsize=(13.7, 7.1), sharey="row" if mode == "memory" else "col")
    for row, exp in enumerate(["M1", "M2"]):
        for col, task in enumerate(TASKS):
            ax = axs[row, col]
            ax.set_title(f"{['7B', '13B'][row]}   /   {NAMES[col]}", weight="bold", pad=9)
            if mode == "time":
                ax.axhline(100, ls="--", color="#697784", lw=1.2)
            for idx, method in enumerate(METHODS):
                vals = [DATA[exp, method, task, keep, ""] for keep in BUDGETS]
                if mode == "quality":
                    scores = [v["score"] for v in vals]
                elif mode == "time":
                    scores = [100 * v["median"] / vals[0]["median"] for v in vals]
                else:
                    scores = [100 * v["peak"] / (24 * 1024) for v in vals]
                series(ax, idx, scores)
            unit = {"quality": UNITS[col], "time": "Relative median time (%)",
                    "memory": "Peak allocated / 24 GiB (%)"}[mode]
            style(ax, BUDGETS, unit)
    finish(fig, axs, mode + ".png", "Unpruned = 100%" if mode == "time" else None)


def random_figure():
    fig, axs = plt.subplots(1, 3, figsize=(13.7, 3.95))
    for j, task in enumerate(TASKS):
        ax = axs[j]
        ax.set_title(NAMES[j], weight="bold", pad=9)
        ax.axhline(0, ls="--", color="#697784", lw=1.2)
        for idx, method in enumerate(METHODS):
            def delta(keep):
                a = DATA["M1", method, task, keep, ""]["score"]
                b = DATA["A1", method, task, keep, ""]["score"]
                return a - b
            series(ax, idx, [delta(k) for k in BUDGETS[1:]])
        style(ax, BUDGETS[1:], ["Accuracy gap (pp)", "CIDEr × 100 gap", "Mean F1 × 100 gap"][j])
    finish(fig, axs, "random.png", "Random mean")


if __name__ == "__main__":
    for mode in ("quality", "time", "memory"):
        main_figure(mode)
    random_figure()
