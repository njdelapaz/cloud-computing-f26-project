"""Task 6.8: figures of the tests (SPEC §11.9).

Usage: .venv/bin/python -m evaluation.figures_tests [--config config/evaluation_sr_test_R0405.yaml]

Reads the config's metrics_out and accounts_out, and comparison.json and days_test.csv (run
evaluation.metrics --collect and evaluation.sr_tests first), and the SR runs' controller logs;
writes to results/phase6/:
  fig_tails_test.png       per size class and seed: the tail wait (mean of the longest-waiting 1%;
                           on seed 1, the range of the three runs of W2 and of each SR policy),
                           and the mean wait with the guard's limit against W2
  fig_days_test.png        the week day by day: each class's mean wait of the jobs submitted on
                           each measured day, per seed
  fig_accounts_test.png    per class, the accounts with the most jobs waiting over 4 h, over the
                           three seeds
  fig_promotions_test.png  each SR policy's promotions of measured jobs per day by class, and the
                           time from promotion to start
Colors: the dataviz reference categorical slots 1-4 in fixed order, by policy: W2 blue (1),
SR-4L12 orange (2), SR-M4 aqua (3), B1 yellow (4). Validated in the bar order B1, W2, SR-4L12,
SR-M4 on the light surface: all checks pass (worst adjacent CVD Delta E 9.2); yellow and aqua
are below 3:1 contrast, so every figure has a legend and the numbers are tables in SPEC §11.9
and comparison.json. The variants with reservations limited by class (W2-NS, SR-4L12-NS) take
their parent's color with diagonal stripes (dashed lines): no six-color order of slots 1-6
passes the palette check with each variant beside its parent. SR-4L8-NS, SR-4L12-NS with large
jobs promoted at 8 h, is orange with cross-hatching (dotted lines). Classes keep the earlier
figures' colors (figures_setup).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import yaml  # noqa: E402

from evaluation.figures import INK, INK2, SURFACE, figure  # noqa: E402
from evaluation.figures_setup import CLASS_COLOR  # noqa: E402
from evaluation.sr_tests import CFG, shown  # noqa: E402
from evaluation.starvation import SIZES, promotion_rows  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
COLOR = {"W2": "#2a78d6", "SR-4L12": "#eb6834", "SR-M4": "#1baf7a", "B1": "#eda100",
         "W2-NS": "#2a78d6", "SR-4L12-NS": "#eb6834", "SR-4L8-NS": "#eb6834"}
HATCH = {"W2-NS": "///", "SR-4L12-NS": "///", "SR-4L8-NS": "xxx"}   # a variant: its parent's color, striped
DASH = {"W2-NS": (0, (4, 2)), "SR-4L12-NS": (0, (4, 2)), "SR-4L8-NS": (0, (1, 1.5))}
GRID = "#e4e3df"


def seed_label(wl: str) -> str:
    return "seed " + wl.rsplit("-s", 1)[1]


def order(cfg: dict) -> list[str]:
    return cfg.get("figure_order", shown(cfg))


def adaptive(cfg: dict) -> list[str]:
    return [p for p in order(cfg) if cfg["policies"][p]["kind"] == "adaptive"]


def fig_tails(df: pd.DataFrame, cfg: dict, res: dict, out: Path) -> None:
    pols, wls = order(cfg), cfg["workloads"]
    m = df[(df["role"] == "matrix") & df["ok"].astype(bool)].set_index(["workload", "policy"])
    bar, g = cfg["bar"], cfg["guards"]
    fig, axes = figure(2, 3, 15, 7.6)
    w = 0.8 / len(pols)
    for k, q in enumerate(SIZES):
        for row, (col, scale, label) in enumerate([(f"wait_tail_h_{q}", 1, "tail wait, hours"),
                                                   (f"wait_mean_min_{q}", 1 / 60, "mean wait, hours")]):
            ax = axes[row][k]
            for i, p in enumerate(pols):
                x = np.arange(len(wls)) + (i - (len(pols) - 1) / 2) * w
                y = [m.loc[(wl, p), col] * scale if (wl, p) in m.index else np.nan for wl in wls]
                ax.bar(x, y, width=w, color=COLOR[p], edgecolor=SURFACE, linewidth=1.2, hatch=HATCH.get(p),
                       label=p)
                if row == 0 and p != cfg["baseline"]:           # seed 1's three runs: their range
                    r = df[(df["workload"] == cfg["noise_workload"]) & (df["policy"] == p) & df["ok"].astype(bool)][col]
                    j = wls.index(cfg["noise_workload"])
                    ax.plot([x[j], x[j]], [r.min(), r.max()], color=INK, linewidth=1.6, zorder=3)
            if row == 1:                                        # the guard: 25% over W2, or 10 min
                for j, wl in enumerate(wls):
                    b = m.loc[(wl, bar), col]
                    lim = max(b * g["class_wait_ratio"], b + g["class_wait_floor_min"]) * scale
                    ax.plot([j - 0.45, j + 0.45], [lim, lim], color=INK, linewidth=1.4, linestyle=(0, (3, 2)),
                            label="guard limit (W2's mean wait +25%, or +10 min)" if j == 0 else None)
            ax.set_xticks(range(len(wls)), [seed_label(wl) for wl in wls])
            ax.set_ylabel(label if k == 0 else "", color=INK2, fontsize=9)
            if row == 0:
                b = res["answers"][cfg["tested"]]["noise_bands"][q]["band"]
                ax.set_title(f"{q} jobs: tail wait  (noise band {b:.0%} for SR-4L12)", color=INK, fontsize=11, loc="left")
            else:
                ax.set_title(f"{q} jobs: mean wait", color=INK, fontsize=11, loc="left")
    h, lab = axes[1][0].get_legend_handles_labels()
    fig.legend(h, lab, loc="upper center", ncol=len(pols) + 1, frameon=False, fontsize=9, bbox_to_anchor=(0.5, 1.0))
    fig.suptitle("R-0405, matrix runs. Tail wait: mean of each class's longest-waiting 1% of measured jobs "
                 "(black line: range of three runs on seed 1)", color=INK, fontsize=10, y=0.02)
    fig.tight_layout(rect=(0, 0.03, 1, 0.96))
    fig.savefig(out / "fig_tails_test.png", dpi=150, facecolor=SURFACE)
    plt.close(fig)


def fig_days(days: pd.DataFrame, cfg: dict, out: Path) -> None:
    pols, wls = order(cfg), cfg["workloads"]
    fig, axes = figure(len(wls), 3, 13, 9)
    for k, q in enumerate(SIZES):
        top = days.loc[days["qos"] == q, "wait_mean_min"].max() / 60 * 1.08
        for r, wl in enumerate(wls):
            ax = axes[r][k]
            for p in pols:
                d = days[(days["workload"] == wl) & (days["policy"] == p) & (days["qos"] == q)].sort_values("day")
                ax.plot(d["day"] + 1, d["wait_mean_min"] / 60, color=COLOR[p], linewidth=2, marker="o",
                        markersize=5, markeredgecolor=SURFACE, markeredgewidth=1, label=p,
                        linestyle=DASH.get(p, "-"))
            ax.set_ylim(0, top)
            ax.set_xticks(range(1, 8))
            if r == 0:
                ax.set_title(f"{q} jobs", color=INK, fontsize=11, loc="left")
            if k == 0:
                ax.set_ylabel(f"{seed_label(wl)}\nmean wait, hours", color=INK2, fontsize=9)
            if r == len(wls) - 1:
                ax.set_xlabel("measured day (Fri 5 - Thu 11 April 2024), by submission", color=INK2, fontsize=9)
    h, lab = axes[0][0].get_legend_handles_labels()
    fig.legend(h, lab, loc="upper center", ncol=len(pols), frameon=False, fontsize=9, bbox_to_anchor=(0.5, 1.0))
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    fig.savefig(out / "fig_days_test.png", dpi=150, facecolor=SURFACE)
    plt.close(fig)


def fig_accounts(acc: pd.DataFrame, cfg: dict, out: Path, top: int = 6) -> None:
    pols = order(cfg)
    a = acc[(acc["role"] == "matrix") & acc["policy"].isin(pols)]
    fig, axes = figure(1, 3, 15, 8.4)
    hgt = 0.8 / len(pols)
    for ax, q in zip(axes[0], SIZES):
        t = a[a["qos"] == q].pivot_table(index="account", columns="policy", values="jobs_over_4h",
                                         aggfunc="sum").reindex(columns=pols).fillna(0)
        t = t[t.sum(axis=1) > 0]
        t = t.loc[t.sum(axis=1).sort_values(ascending=False).index].head(top).iloc[::-1]
        y = np.arange(top - len(t), top)                    # same bar thickness in every panel, top-aligned
        ax.set_ylim(-0.6, top - 0.4)
        for i, p in enumerate(pols):
            off = ((len(pols) - 1) / 2 - i) * hgt
            ax.barh(y + off, t[p], height=hgt, color=COLOR[p], edgecolor=SURFACE, linewidth=1.0,
                    hatch=HATCH.get(p), label=p)
            for yi, v in zip(y + off, t[p]):
                ax.text(v, yi, f" {int(v)}", va="center", fontsize=6.5, color=INK2)
        ax.set_yticks(y, t.index)
        ax.xaxis.grid(True, color=GRID, linewidth=0.8)
        ax.yaxis.grid(False)
        ax.set_title(f"{q} jobs", color=INK, fontsize=11, loc="left")
        ax.set_xlabel("measured jobs waiting over 4 h, three seeds", color=INK2, fontsize=9)
        ax.set_xlim(0, max(1, t.to_numpy().max()) * 1.15)
    h, lab = axes[0][0].get_legend_handles_labels()
    fig.legend(h, lab, loc="upper center", ncol=len(pols), frameon=False, fontsize=9, bbox_to_anchor=(0.5, 1.0))
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    fig.savefig(out / "fig_accounts_test.png", dpi=150, facecolor=SURFACE)
    plt.close(fig)


def fig_promotions(cfg: dict, out: Path) -> None:
    wls = cfg["workloads"]
    days_n = {wl: json.loads((ROOT / "workloads" / "traces" / wl / "manifest.json").read_text())["measured_days"]
              for wl in wls}
    groups = [(t, wl) for t in adaptive(cfg) for wl in wls]
    rows = {(t, wl): promotion_rows(cfg, t, wl) for t, wl in groups}
    labels = [f"{t}\n{seed_label(wl)}" for t, wl in groups]
    fig, axes = figure(1, 2, 15, 5.2)
    ax = axes[0][0]
    bottom = np.zeros(len(groups))
    for q in SIZES:
        v = np.array([((rows[g]["segment"] == "measured") & (rows[g]["qos"] == q)).sum() / days_n[g[1]]
                      for g in groups])
        if v.any():
            ax.bar(range(len(groups)), v, bottom=bottom, width=0.6, color=CLASS_COLOR[q], edgecolor=SURFACE,
                   linewidth=2, label=q)
        bottom += v
    for i, b in enumerate(bottom):
        ax.text(i, b + 0.5, f"{b:.1f}", ha="center", fontsize=9, color=INK2)
    ax.set_xticks(range(len(groups)), labels, fontsize=7, rotation=30, ha="right", rotation_mode="anchor")
    ax.set_ylabel("promotions per measured day", color=INK2, fontsize=9)
    ax.set_title("Measured jobs promoted, by class", color=INK, fontsize=11, loc="left")
    ax.legend(frameon=False, fontsize=9)
    ax = axes[0][1]
    data = [rows[g]["promotion_to_start_h"].dropna().to_numpy() for g in groups]
    bp = ax.boxplot(data, widths=0.5, patch_artist=True, showfliers=True,
                    medianprops={"color": INK, "linewidth": 1.6},
                    flierprops={"marker": "o", "markersize": 3, "markerfacecolor": INK2, "markeredgewidth": 0})
    for box in bp["boxes"]:
        box.set(facecolor="#c9c8c3", edgecolor=SURFACE)
    ax.set_xticks(range(1, len(groups) + 1), labels, fontsize=7, rotation=30, ha="right", rotation_mode="anchor")
    ax.set_ylabel("hours from promotion to start", color=INK2, fontsize=9)
    ax.set_title("Time from promotion (medium at 4 h, large at 12 h; 8 h in SR-4L8-NS) to start", color=INK,
                 fontsize=11, loc="left")
    fig.tight_layout()
    fig.savefig(out / "fig_promotions_test.png", dpi=150, facecolor=SURFACE)
    plt.close(fig)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--config", type=Path, default=CFG)
    a = p.parse_args()
    cfg = yaml.safe_load((ROOT / a.config).read_text())
    out = ROOT / Path(cfg["metrics_out"]).parent
    res = json.loads((out / "comparison.json").read_text())
    fig_tails(pd.read_csv(ROOT / cfg["metrics_out"]), cfg, res, out)
    fig_days(pd.read_csv(out / "days_test.csv"), cfg, out)
    fig_accounts(pd.read_csv(ROOT / cfg["accounts_out"]), cfg, out)
    fig_promotions(cfg, out)
    print("figures ->", out.relative_to(ROOT))


if __name__ == "__main__":
    main()
