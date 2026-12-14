"""The R-0405 policies against B1 (requested 2026-12-07; REPORT_R0405.md).

Usage: .venv/bin/python -m evaluation.figures_b1 [--config config/evaluation_sr_test_R0405.yaml]

Reads comparison.json (run evaluation.sr_tests first) and writes to its folder:
  fig_vs_b1.png   per size class and policy, each seed's tail wait S_c divided by B1's (top) and
                  its mean wait divided by B1's (bottom), on a log scale. The gray box is the
                  policy's noise band around 1, as the §11.9 rule uses it against B1 (for W2, the
                  first tested policy's bands); the dashed line in the bottom row is the
                  mean-wait guard's 25% (the guard also allows a rise of 10 minutes).
Colors follow figures_tests (W2 blue, SR-4L12 orange, SR-M4 aqua; a variant in its parent's
color); the first SR-4, a record, is neutral gray. The policy is named on the axis, so color
only groups the families; seeds are marker shapes.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import yaml  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402
from matplotlib.ticker import FixedLocator, NullLocator  # noqa: E402

from evaluation.figures import INK, INK2, SURFACE, figure  # noqa: E402
from evaluation.figures_tests import COLOR, GRID  # noqa: E402
from evaluation.sr_tests import CFG, baseline_bands as bands  # noqa: E402
from evaluation.starvation import SIZES  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
ORDER = ["W2", "W2-NS", "SR-4", "SR-4L12", "SR-4L12-NS", "SR-4L8-NS", "SR-M4"]
COLORS = {**COLOR, "SR-4": INK2}
MARKER = ["o", "s", "^"]                          # seeds 1, 2, 3
TICKS = [0.125, 0.25, 0.5, 1, 2, 4, 8]


def fig_vs_b1(res: dict, cfg: dict, out: Path) -> None:
    base, wls, ex = res["baseline"], cfg["workloads"], res["extras"]
    pols = [p for p in ORDER if p in ex]
    b = bands(res)
    fig, axes = figure(2, 3, 15, 8.2)
    for row, (col, label) in enumerate([("wait_tail_h", "tail wait ÷ B1's"),
                                         ("wait_mean_min", "mean wait ÷ B1's")]):
        for k, q in enumerate(SIZES):
            ax = axes[row][k]
            ax.set_yscale("log")
            ax.axhline(1, color=INK, linewidth=1.2, zorder=1)
            if row == 1:
                ax.axhline(cfg["guards"]["class_wait_ratio"], color=INK, linewidth=1.2,
                           linestyle=(0, (3, 2)), zorder=1)
            for i, p in enumerate(pols):
                if row == 0:
                    lo, hi = 1 - b[p][q], 1 + b[p][q]
                    ax.add_patch(plt.Rectangle((i - 0.36, lo), 0.72, hi - lo, color=GRID, zorder=0,
                                               linewidth=0))
                for j, wl in enumerate(wls):
                    y = ex[p][wl]["class"][q][col] / ex[base][wl]["class"][q][col]
                    ax.scatter(i + (j - 1) * 0.2, y, marker=MARKER[j], s=58, color=COLORS[p],
                               edgecolors=SURFACE, linewidths=1.5, zorder=3)
            ax.set_xticks(range(len(pols)), pols, fontsize=8, rotation=30, ha="right",
                          rotation_mode="anchor")
            ax.set_xlim(-0.6, len(pols) - 0.4)
            ax.set_ylim(0.1, 8)
            ax.yaxis.set_major_locator(FixedLocator(TICKS))
            ax.yaxis.set_minor_locator(NullLocator())
            ax.set_yticks(TICKS, [f"{t:g}" for t in TICKS])
            ax.yaxis.grid(True, color=GRID, linewidth=0.8)
            ax.xaxis.grid(False)
            if k == 0:
                ax.set_ylabel(label + "\n(below 1: shorter than B1)", color=INK2, fontsize=9)
            ax.set_title(f"{q} jobs: {'tail wait' if row == 0 else 'mean wait'}", color=INK,
                         fontsize=11, loc="left")
    handles = [Line2D([], [], marker=MARKER[j], linestyle="", color=INK2, markersize=7,
                      label=f"seed {j + 1}") for j in range(len(wls))]
    handles += [Patch(color=GRID, label="noise band (within it: no change)"),
                Line2D([], [], color=INK, linewidth=1.2, label="B1"),
                Line2D([], [], color=INK, linewidth=1.2, linestyle=(0, (3, 2)),
                       label="mean-wait guard, +25% (or +10 min)")]
    fig.legend(handles=handles, loc="upper center", ncol=len(handles), frameon=False, fontsize=9,
               bbox_to_anchor=(0.5, 1.0))
    fig.suptitle("R-0405, matrix runs: each policy against B1 on the same seed, log scale. Tail wait: "
                 "mean of each class's longest-waiting 1% of measured jobs", color=INK, fontsize=10, y=0.02)
    fig.tight_layout(rect=(0, 0.03, 1, 0.95))
    fig.savefig(out / "fig_vs_b1.png", dpi=150, facecolor=SURFACE)
    plt.close(fig)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--config", type=Path, default=CFG)
    a = p.parse_args()
    cfg = yaml.safe_load((ROOT / a.config).read_text())
    out = ROOT / Path(cfg["metrics_out"]).parent
    res = json.loads((out / "comparison.json").read_text())
    fig_vs_b1(res, cfg, out)
    print("figure ->", (out / "fig_vs_b1.png").relative_to(ROOT))


if __name__ == "__main__":
    main()
