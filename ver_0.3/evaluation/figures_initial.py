"""Task 6.6: figures of the initial test (SPEC §11.8).

Usage: .venv/bin/python -m evaluation.figures_initial [--config config/evaluation_sr_initial.yaml]

Reads metrics_initial.csv, accounts_initial.csv and initial.json (run evaluation.metrics
--collect and evaluation.starvation first) and the SR-4 runs' controller logs; writes to
results/phase6/:
  fig_tails_initial.png       each size class's tail wait (mean of its longest-waiting 1%) per
                              seed and setting; on seed 1, the range of W2's and SR-4's three runs
  fig_accounts_initial.png    per class, the accounts with jobs waiting over 4 h: how many under the
                              bar (W*) and under SR-4, over the three seeds
  fig_promotions_initial.png  SR-4's promotions of measured jobs per day by class, and the time
                              from promotion to start
Colors: W1-W3 are an ordinal ramp of the dataviz reference blue (steps 350, 550, 700; ordinal
check passes), SR-4 takes categorical orange (slot 2), separate from every blue by Delta E 24+
under colour-vision deficiency. Classes keep the earlier figures' colors (figures_setup).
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
from evaluation.starvation import SIZES, promotion_rows  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
CFG = ROOT / "config" / "evaluation_sr_initial.yaml"
COLOR = {"W1": "#5598e7", "W2": "#1c5cab", "W3": "#0d366b", "SR-4": "#eb6834"}


def seed_label(wl: str) -> str:
    return "seed " + wl.rsplit("-s", 1)[1]


def fig_tails(df: pd.DataFrame, res: dict, cfg: dict, out: Path) -> None:
    pols = [*cfg["bar_candidates"], cfg["tested"]]
    wls = cfg["workloads"]
    m = df[(df["role"] == "matrix") & df["ok"].astype(bool)].set_index(["workload", "policy"])
    fig, axes = figure(1, 3, 13, 4.3)
    w = 0.19
    for ax, q in zip(axes[0], SIZES):
        col = f"wait_tail_h_{q}"
        for i, p in enumerate(pols):
            x = np.arange(len(wls)) + (i - 1.5) * w
            y = [m.loc[(wl, p), col] if (wl, p) in m.index else np.nan for wl in wls]
            ax.bar(x, y, width=w, color=COLOR[p], edgecolor=SURFACE, linewidth=1.5, label=p)
            if p in (cfg["reference"], cfg["tested"]):       # seed 1's three runs: their range
                r = df[(df["workload"] == cfg["noise_workload"]) & (df["policy"] == p)][col]
                j = wls.index(cfg["noise_workload"])
                ax.plot([x[j], x[j]], [r.min(), r.max()], color=INK, linewidth=1.6, zorder=3)
        ax.set_xticks(range(len(wls)), [seed_label(wl) for wl in wls])
        band = res["noise_bands"][q]["band"]
        ax.set_title(f"{q} jobs  (noise band {band:.0%})", color=INK, fontsize=11, loc="left")
        ax.set_ylabel("tail wait, hours" if q == "small" else "", color=INK2, fontsize=9)
    h, lab = axes[0][0].get_legend_handles_labels()
    fig.legend(h, lab, loc="upper center", ncol=4, frameon=False, fontsize=9, bbox_to_anchor=(0.5, 1.0))
    fig.suptitle("Tail wait by size class: mean of each class's longest-waiting 1% of measured jobs "
                 "(black line: range of three runs on seed 1)", color=INK, fontsize=10, y=0.04)
    fig.tight_layout(rect=(0, 0.06, 1, 0.94))
    fig.savefig(out / "fig_tails_initial.png", dpi=150, facecolor=SURFACE)
    plt.close(fig)


def fig_accounts(acc: pd.DataFrame, res: dict, out: Path, top: int = 6) -> None:
    bar, test = res["bar"], res["tested"]
    a = acc[acc["role"] == "matrix"]
    fig, axes = figure(1, 3, 13, 4.3)
    for ax, q in zip(axes[0], SIZES):
        x = a[(a["qos"] == q) & a["policy"].isin([bar, test])]
        t = x.pivot_table(index="account", columns="policy", values="jobs_over_4h", aggfunc="sum").fillna(0)
        t = t.reindex(columns=[bar, test], fill_value=0)
        t = t[(t[bar] + t[test]) > 0].sort_values([bar, test], ascending=False).head(top).iloc[::-1]
        y = np.arange(top - len(t), top)                # same bar thickness in every panel, top-aligned
        ax.set_ylim(-0.6, top - 0.4)
        hgt = 0.38
        for k, (p, off) in enumerate([(bar, hgt / 2), (test, -hgt / 2)]):
            ax.barh(y + off, t[p], height=hgt, color=COLOR[p], edgecolor=SURFACE, linewidth=1.5,
                    label=f"{p}" + (" (the bar)" if p == bar else ""))
            for yi, v in zip(y + off, t[p]):
                ax.text(v + 0.5, yi, f"{int(v)}", va="center", fontsize=8, color=INK2)
        ax.set_yticks(y, t.index)
        ax.xaxis.grid(True, color="#e4e3df", linewidth=0.8)
        ax.yaxis.grid(False)
        ax.set_title(f"{q} jobs", color=INK, fontsize=11, loc="left")
        ax.set_xlabel("measured jobs waiting over 4 h, three seeds", color=INK2, fontsize=9)
    h, lab = axes[0][0].get_legend_handles_labels()
    fig.legend(h, lab, loc="upper center", ncol=2, frameon=False, fontsize=9, bbox_to_anchor=(0.5, 1.0))
    fig.tight_layout(rect=(0, 0, 1, 0.92))
    fig.savefig(out / "fig_accounts_initial.png", dpi=150, facecolor=SURFACE)
    plt.close(fig)


def fig_promotions(cfg: dict, res: dict, out: Path) -> None:
    test, wls = res["tested"], cfg["workloads"]
    rows = {wl: promotion_rows(cfg, test, wl) for wl in wls}
    fig, axes = figure(1, 2, 12, 4.2)
    ax = axes[0][0]
    bottom = np.zeros(len(wls))
    for q in SIZES:
        v = np.array([(rows[wl][(rows[wl]["segment"] == "measured") & (rows[wl]["qos"] == q)].shape[0]) / 2
                      for wl in wls])
        ax.bar(range(len(wls)), v, bottom=bottom, width=0.6, color=CLASS_COLOR[q], edgecolor=SURFACE,
               linewidth=2, label=q)
        bottom += v
    for i, b in enumerate(bottom):
        ax.text(i, b + 1, f"{b:g}", ha="center", fontsize=9, color=INK2)
    ax.set_xticks(range(len(wls)), [seed_label(wl) for wl in wls])
    ax.set_ylabel("promotions per measured day", color=INK2, fontsize=9)
    ax.set_title("Measured jobs promoted by SR-4, by class", color=INK, fontsize=11, loc="left")
    ax.legend(frameon=False, fontsize=9)
    ax = axes[0][1]
    data = [rows[wl]["promotion_to_start_h"].dropna().to_numpy() for wl in wls]
    bp = ax.boxplot(data, widths=0.5, patch_artist=True, showfliers=True,
                    medianprops={"color": INK, "linewidth": 1.6},
                    flierprops={"marker": "o", "markersize": 3, "markerfacecolor": INK2, "markeredgewidth": 0})
    for box in bp["boxes"]:                             # neutral: orange is the large class here
        box.set(facecolor="#c9c8c3", edgecolor=SURFACE)
    ax.set_xticks(range(1, len(wls) + 1), [seed_label(wl) for wl in wls])
    ax.set_ylabel("hours from promotion to start", color=INK2, fontsize=9)
    ax.set_title("Time from promotion (at 4 h) to start, every promoted job", color=INK, fontsize=11, loc="left")
    fig.tight_layout()
    fig.savefig(out / "fig_promotions_initial.png", dpi=150, facecolor=SURFACE)
    plt.close(fig)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--config", type=Path, default=CFG)
    a = p.parse_args()
    cfg = yaml.safe_load((ROOT / a.config).read_text())
    out = ROOT / Path(cfg["metrics_out"]).parent
    df = pd.read_csv(ROOT / cfg["metrics_out"])
    res = json.loads((out / "initial.json").read_text())
    fig_tails(df, res, cfg, out)
    fig_accounts(pd.read_csv(ROOT / cfg["accounts_out"]), res, out)
    fig_promotions(cfg, res, out)
    print("figures ->", out.relative_to(ROOT))


if __name__ == "__main__":
    main()
