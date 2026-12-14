"""Task 5.6: figures for the five-day tests (SPEC §10), from results/phase5/.

Usage: .venv/bin/python -m evaluation.figures_test

Reads metrics.csv, comparison.json and favored.json (run evaluation.verdict and
evaluation.favored --config config/evaluation_test.yaml first), and the setup's
results/phase4/favored.json for reference. Writes results/phase5/:
  fig_mean_wait.png   mean wait of B1 and A4M-tight-120 on every workload, one panel per kind
                      (bars: the matrix runs; dots on seed 1: all three runs), with the ratio
                      and whether the workload is judged
  fig_ratios.png      ratio of A4M's mean wait to B1's on every workload, for all jobs and per
                      size class; class cells above the 25% guard are marked
  fig_targeted.png    medium jobs waiting when a medium spell began, and the other jobs then,
                      against the same jobs under B1, per kind, with the setup's values; and the
                      job-hours each group saved or lost
  fig_shift_days.png  T-shift day by day: mean wait of each measured day's jobs under B1 and
                      A4M, one panel per seed (seed 1 with its repeat runs)
Colors: B1 and A4M take categorical slots 6 (green) and 7 (violet) of the dataviz reference
palette (validated as a pair: all checks pass on the light surface), so they never collide with
the size classes, which keep the setup's aqua / blue / orange. The ratio map uses the reference
diverging pair (blue lower than B1, red higher, gray midpoint), and every cell carries its value.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import yaml  # noqa: E402
from matplotlib.colors import TwoSlopeNorm  # noqa: E402

from evaluation.figures import INK, INK2, SURFACE, figure  # noqa: E402
from evaluation.figures_setup import CLASS_COLOR, DIVERGING  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
CFG = ROOT / "config" / "evaluation_test.yaml"
OUT = ROOT / "results" / "phase5"
SETUP = ROOT / "results" / "phase4" / "favored.json"
POL = "A4M-tight-120"
REF = "B1"
COLOR = {REF: "#008300", POL: "#6250d6"}
KINDS = {"T-nat": "T-nat: five natural days", "T-shift": "T-shift: one pattern a day",
         "T-over": "T-over: 60 bursts"}
DAYS = ["Mon\nnat", "Tue\nacct", "Wed\nalt", "Thu\nover", "Fri\nnat"]
BOX = dict(boxstyle="round,pad=0.15", facecolor=SURFACE, edgecolor="none", alpha=0.9)


def _runs(m: pd.DataFrame, wl: str, pol: str) -> pd.DataFrame:
    return m[(m["workload"] == wl) & (m["policy"] == pol) & m["ok"]]


def fig_mean_wait(m: pd.DataFrame, comp: dict) -> None:
    res = comp["policies"][POL]
    pairs = {p["workload"]: p for p in res["pairs"] if p["complete"]}
    fig, axes = figure(1, 3, 13, 4.6)
    for ax, (kind, title) in zip(axes[0], KINDS.items()):
        v = res["verdict"][kind]
        band = comp["noise_bands"][kind]["band"]
        top = 0.0
        for i, seed in enumerate((1, 2, 3)):
            wl = f"{kind}-s{seed}"
            for j, pol in enumerate((REF, POL)):
                r = _runs(m, wl, pol)
                x = i + (j - 0.5) * 0.36
                y = float(r[r["role"] == "matrix"]["wait_mean_min"].iloc[0])
                ax.bar(x, y, width=0.34, color=COLOR[pol], edgecolor=SURFACE, linewidth=2,
                       label=pol if i == 0 else None)
                if seed == 1:
                    ax.scatter([x] * len(r), r["wait_mean_min"], s=16, color=INK, zorder=3,
                               linewidths=0, label="seed 1: each of three runs" if j == 1 else None)
                top = max(top, float(r["wait_mean_min"].max()))
            p = pairs[wl]
            ax.annotate(f"×{p['ratio']:.2f}", (i, max(p[f'{REF}_wait_mean_min'], p['wait_mean_min'])),
                        xytext=(0, 6), textcoords="offset points", ha="center", va="bottom",
                        fontsize=9, color=INK, fontweight="bold", bbox=BOX, zorder=4)
        ax.set_ylim(0, top * 1.25)
        ax.set_xticks(range(3), [f"seed {s}\n" + ("judged" if pairs[f"{kind}-s{s}"]["judged"]
                                                 else "calm: not judged") for s in (1, 2, 3)],
                      fontsize=9)
        ax.set_title(f"{title}\nnoise band {band:.2f}; {v['status']}", fontsize=10, color=INK,
                     loc="left")
        ax.set_ylabel("Mean wait (min)" if kind == "T-nat" else "", fontsize=9, color=INK2)
    axes[0][0].legend(frameon=False, fontsize=8, loc="upper left", labelcolor=INK2)
    fig.suptitle(f"Mean wait, B1 against {POL} (measured days; ×: A4M / B1, matrix runs). "
                 f"Answer by SPEC §10.6: {res['answer']}", fontsize=11, color=INK, x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(OUT / "fig_mean_wait.png", dpi=150, facecolor=SURFACE)
    plt.close(fig)


def fig_ratios(comp: dict, cfg: dict) -> None:
    res = comp["policies"][POL]
    pairs = {p["workload"]: p for p in res["pairs"] if p["complete"]}
    wls = [w for k in KINDS for w in cfg["workloads"] if w.startswith(k + "-")]
    rows = [("all jobs", None), ("small", "small"), ("medium", "medium"), ("large", "large")]
    lim = cfg["guards"]["class_wait_ratio"]
    ratio = np.array([[pairs[w]["ratio"] if q is None else pairs[w]["class_ratio"][q] for w in wls]
                      for _, q in rows])
    fig, axes = figure(1, 1, 12, 4.4)
    ax = axes[0][0]
    ax.grid(False)
    lo, hi = 0.25, 4.0
    norm = TwoSlopeNorm(vcenter=0.0, vmin=math.log(lo), vmax=math.log(hi))
    im = ax.imshow(np.log(np.clip(ratio, lo, hi)), cmap=DIVERGING, norm=norm, aspect="auto")
    for i, (_, q) in enumerate(rows):
        for k, w in enumerate(wls):
            over = q is not None and ratio[i, k] > lim
            ax.text(k, i, f"{ratio[i, k]:.2f}" + (" ▲" if over else ""), ha="center", va="center",
                    fontsize=9, color=INK, fontweight="bold" if i == 0 or over else "normal")
    labels = []
    for w in wls:
        p = pairs[w]
        labels.append(f"{w.replace('T-', '')}\nB1 {p['B1_wait_mean_min']:.0f} min"
                      + ("" if p["judged"] else "\ncalm"))
    ax.set_xticks(range(len(wls)), labels, fontsize=8)
    ax.set_yticks(range(len(rows)), [r for r, _ in rows], fontsize=9)
    for k in (3, 6):
        ax.axvline(k - 0.5, color=SURFACE, linewidth=3)
    ax.axhline(0.5, color=SURFACE, linewidth=3)
    cb = fig.colorbar(im, ax=ax, fraction=0.025, pad=0.01,
                      ticks=[math.log(v) for v in (0.25, 0.5, 1.0, 2.0, 4.0)])
    cb.ax.set_yticklabels(["0.25", "0.5", "1", "2", "4+"], fontsize=8, color=INK2)
    cb.outline.set_visible(False)
    cb.set_label("A4M mean wait / B1's (log scale; blue lower, red higher)", fontsize=8, color=INK2)
    ax.set_title(f"{POL} against B1, every workload, all jobs and each size class "
                 f"(▲ above the {lim:.2f} class guard)", fontsize=10, color=INK, loc="left")
    fig.tight_layout()
    fig.savefig(OUT / "fig_ratios.png", dpi=150, facecolor=SURFACE)
    plt.close(fig)


def _group(rows: list[dict], grouping: str, group: str, **key) -> dict | None:
    for r in rows:
        if (r["phase"] == "active-medium" and r["grouping"] == grouping and r["group"] == group
                and all(r.get(k) == v for k, v in key.items())):
            return r
    return None


def fig_targeted(fav: dict, setup: dict) -> None:
    cols = ["all"] + list(KINDS)
    get = lambda grouping, group, c: (_group(fav["summary"], grouping, group, policy=POL) if c == "all"
                                      else _group(fav["by_pattern"], grouping, group, policy=POL, pattern=c))
    ref = {g: _group(setup["summary"], "waiting_at_start", g, policy="A4-tight-120")["ratio"]
           for g in ("targeted", "others")}
    fig, axes = figure(1, 2, 12.5, 4.8)
    ax = axes[0][0]
    x = np.arange(len(cols))
    series = [(("waiting_at_start", "targeted"), "medium jobs waiting when a medium spell began",
               dict(color=CLASS_COLOR["medium"], marker="o", s=70), "targeted"),
              (("waiting_at_start", "others"), "other jobs waiting when it began",
               dict(color=INK2, marker="s", s=50), "others"),
              (("mostly_in_phase", "targeted"), "medium jobs whose wait was mostly in the spell "
               "(selects on outcome)", dict(facecolor=SURFACE, edgecolor=CLASS_COLOR["medium"],
                                            marker="o", s=45, linewidths=1.5), None)]
    ax.axhline(1, color=INK2, linewidth=1, linestyle=(0, (4, 3)))
    for (grouping, group), label, kw, setup_key in series:
        y = [get(grouping, group, c)["ratio"] for c in cols]
        ax.scatter(x, y, label=label, zorder=3, **kw)
        if setup_key:
            for xi, v in zip(x, y):
                ax.annotate(f"{v:.2f}", (xi, v), xytext=(10, 0), textcoords="offset points",
                            va="center", fontsize=8, color=INK, bbox=BOX, zorder=4)
            ax.hlines(ref[setup_key], -0.4, len(cols) - 0.6, color=kw.get("color", INK2),
                      linewidth=1, linestyle=(0, (1, 2)))
            ax.text(len(cols) - 0.55, ref[setup_key], f"setup {ref[setup_key]:.2f}", fontsize=8,
                    color=INK2, va="center")
    ax.set_yscale("log")
    ax.set_ylim(0.04, 3)
    ax.set_yticks([0.05, 0.1, 0.25, 0.5, 1, 2], ["0.05", "0.1", "0.25", "0.5", "1", "2"])
    ax.minorticks_off()
    ax.set_xlim(-0.5, len(cols) + 0.1)
    ax.set_xticks(x, ["all 9" if c == "all" else c for c in cols], fontsize=9)
    ax.set_ylabel("Mean wait / same jobs under B1", fontsize=9, color=INK2)
    ax.set_title("Medium spells: who waited less than under B1?", fontsize=10, color=INK, loc="left")
    ax.legend(frameon=False, fontsize=8, loc="upper left", bbox_to_anchor=(0, -0.1), labelcolor=INK2)
    ax = axes[0][1]
    w = 0.36
    for j, (group, color, label) in enumerate((("targeted", CLASS_COLOR["medium"], "medium jobs waiting when it began"),
                                              ("others", INK2, "other jobs waiting when it began"))):
        y = [get("waiting_at_start", group, c)["net_saved_h"] / 1000 for c in cols]
        xs = x + (j - 0.5) * w
        ax.bar(xs, y, width=w - 0.02, color=color, edgecolor=SURFACE, linewidth=2, label=label)
        for xi, v in zip(xs, y):
            ax.annotate(f"{v:+.1f}", (xi, v), xytext=(0, 4 if v >= 0 else -4), textcoords="offset points",
                        ha="center", va="bottom" if v >= 0 else "top", fontsize=8, color=INK)
    ax.axhline(0, color=INK2, linewidth=1)
    ax.set_xticks(x, ["all 9" if c == "all" else c for c in cols], fontsize=9)
    ax.set_ylabel("Net job-hours saved against B1 (thousands)", fontsize=9, color=INK2)
    ax.set_title("What medium spells saved and cost (job-hours)", fontsize=10, color=INK, loc="left")
    ax.legend(frameon=False, fontsize=8, loc="upper left", bbox_to_anchor=(0, -0.1), labelcolor=INK2)
    lo, hi = ax.get_ylim()
    ax.set_ylim(lo * 1.15, hi * 1.25)
    fig.suptitle(f"{POL}: the jobs a medium spell targets, and the others (measured days, matrix runs)",
                 fontsize=11, color=INK, x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(OUT / "fig_targeted.png", dpi=150, facecolor=SURFACE)
    plt.close(fig)


def fig_shift_days(m: pd.DataFrame, comp: dict) -> None:
    pairs = {p["workload"]: p for p in comp["policies"][POL]["pairs"] if p["complete"]}
    fig, axes = figure(1, 3, 13, 4.6)
    cols = [f"wait_mean_min_day{d}" for d in range(5)]
    x = np.arange(5)
    for ax, seed in zip(axes[0], (1, 2, 3)):
        wl = f"T-shift-s{seed}"
        for pol in (REF, POL):
            r = _runs(m, wl, pol)
            for _, row in r[r["role"] != "matrix"].iterrows():
                ax.plot(x, row[cols].astype(float), color=COLOR[pol], linewidth=1, alpha=0.45)
            mat = r[r["role"] == "matrix"].iloc[0]
            ax.plot(x, mat[cols].astype(float), color=COLOR[pol], linewidth=2.2, marker="o",
                    markersize=7, markeredgecolor=SURFACE, markeredgewidth=1.5, label=pol)
        ax.set_yscale("log")
        ax.set_ylim(2, 2000)
        ax.set_yticks([3, 10, 30, 100, 300, 1000], ["3", "10", "30", "100", "300", "1000"])
        ax.minorticks_off()
        dr = list(pairs[wl]["day_ratio"].values())
        ax.set_xticks(x, [f"{d}\n×{v:.2f}" for d, v in zip(DAYS, dr)], fontsize=8)
        ax.set_title(f"{wl}: all days ×{pairs[wl]['ratio']:.2f}", fontsize=10, color=INK, loc="left")
        ax.set_ylabel("Mean wait of the day's jobs (min)" if seed == 1 else "", fontsize=9, color=INK2)
    h, lab = axes[0][0].get_legend_handles_labels()
    h += [plt.Line2D([], [], color=INK2, linewidth=1, alpha=0.45)]
    lab += ["faint: seed 1's two repeat runs\nof each, in its color"]
    axes[0][0].legend(h, lab, frameon=False, fontsize=8, loc="upper left", labelcolor=INK2)
    fig.suptitle("T-shift day by day: B1 against A4M-tight-120 (×: A4M / B1 for the day's jobs, "
                 "matrix runs)", fontsize=11, color=INK, x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(OUT / "fig_shift_days.png", dpi=150, facecolor=SURFACE)
    plt.close(fig)


def main() -> None:
    cfg = yaml.safe_load(CFG.read_text())
    m = pd.read_csv(OUT / "metrics.csv")
    m["ok"] = m["ok"].astype(bool)
    comp = json.loads((OUT / "comparison.json").read_text())
    fav = json.loads((OUT / "favored.json").read_text())
    setup = json.loads(SETUP.read_text())
    fig_mean_wait(m, comp)
    fig_ratios(comp, cfg)
    fig_targeted(fav, setup)
    fig_shift_days(m, comp)
    print("figures ->", sorted(p.name for p in OUT.glob("fig_*.png")))


if __name__ == "__main__":
    main()
