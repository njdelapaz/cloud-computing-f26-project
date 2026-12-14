"""Task 4.7: figures for the Phase 4 setup (SPEC §9.6), from results/phase4/.

Usage: .venv/bin/python -m evaluation.figures_setup

Reads metrics.csv, selection.json and favored.json (run evaluation.select and
evaluation.favored --config config/evaluation_setup.yaml first). Writes results/phase4/:
  fig_scores.png      score (geometric-mean ratio of mean wait to B1) against the target
                      level (stage 1) and against T_stable (stage 2), with each pattern's
                      geometric mean and the tie zone of the noise band
  fig_ratios.png      ratio of mean wait to B1 for every A4 setting on every workload
  fig_targeted.png    jobs waiting when a medium or large spell began: mean wait against
                      the same jobs under B1, targeted class and others; and SPEC §9.6's
                      "mostly in the spell" grouping
  fig_timeline.png    the chosen setting (A4-tight-120) on D-alt-s1 and D-over-s1: each
                      class's median wait against its target, the phases, and the pattern
Colors: the validated categorical slots (dataviz reference palette), as in Phase 3: patterns
take slots 1-4; size classes small / medium / large take aqua / blue / orange throughout; the
ratio map uses the reference diverging pair (blue lower than B1, red higher, gray midpoint),
and every cell carries its value.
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
from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

from evaluation.figures import GRID, INK, INK2, SURFACE, figure, style  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
CFG = ROOT / "config" / "evaluation_setup.yaml"
OUT = ROOT / "results" / "phase4"
PATTERNS = {"D-nat": "nat", "D-acct": "acct", "D-alt": "alt", "D-over": "over"}
PAT_COLOR = {"D-nat": "#2a78d6", "D-acct": "#eb6834", "D-alt": "#1baf7a", "D-over": "#eda100"}
CLASS_COLOR = {"small": "#1baf7a", "medium": "#2a78d6", "large": "#eb6834"}
DIVERGING = LinearSegmentedColormap.from_list("lower_higher", ["#2a78d6", "#f0efec", "#e34948"])
STABLE_FILL = "#e4e3df"
SETTINGS = ["A4-tight-0", "A4-tight-30", "A4-tight-60", "A4-tight-120", "A4-tight-240",
            "A4-tight-480", "A4-middle-60", "A4-loose-60"]
CHOSEN = "A4-tight-120"


def short(pol: str) -> str:
    """A4-tight-120 -> tight 120."""
    _, level, t = pol.split("-")
    return f"{level} {t}"


def fig_scores(sel: dict) -> None:
    fig, axes = figure(1, 2, 11, 4.2)
    panels = [(sel["stage1"], ["A4-tight-60", "A4-middle-60", "A4-loose-60"],
               ["tight", "middle", "loose"], "Stage 1: target level (T_stable 60 min)"),
              (sel["stage2"], ["A4-tight-0", "A4-tight-30", "A4-tight-60", "A4-tight-120",
                               "A4-tight-240", "A4-tight-480"],
               ["0", "30", "60", "120", "240", "480"], "Stage 2: T_stable (min), tight targets")]
    for ax, (st, pols, labels, title) in zip(axes[0], panels):
        x = np.arange(len(pols))
        scores = [st["settings"][p]["score"] for p in pols]
        best = min(scores)
        ax.axhspan(best, best * (1 + st["mean_band"]), color=STABLE_FILL, alpha=0.6, linewidth=0)
        ax.axhline(1, color=INK2, linewidth=1, linestyle=(0, (4, 3)))
        ax.text(len(pols) - 0.55, 1.0, "B1", fontsize=8, color=INK2, va="bottom", ha="right")
        for pat, name in PATTERNS.items():
            y = [st["settings"][p]["by_pattern"][pat]["ratio_geomean"] for p in pols]
            ax.plot(x, y, color=PAT_COLOR[pat], linewidth=1.5, marker="o", markersize=5,
                    markeredgecolor=SURFACE, markeredgewidth=1.2, label=name, zorder=2)
        ax.plot(x, scores, color=INK, linewidth=2.5, marker="o", markersize=8,
                markeredgecolor=SURFACE, markeredgewidth=2, label="score (12 workloads)", zorder=3)
        box = dict(boxstyle="round,pad=0.2", facecolor=SURFACE, edgecolor="none", alpha=0.9)
        for xi, (p, s) in enumerate(zip(pols, scores)):
            ax.annotate(f"{s:.2f}", (xi, s), xytext=(0, 9), textcoords="offset points",
                        ha="center", va="bottom", fontsize=9, color=INK, fontweight="bold",
                        bbox=box, zorder=4)
            tag = "chosen" if p == st["chosen"] else (
                "rule's pick" if p == st["choice"] and st.get("overridden") else "")
            if tag:
                ax.text(xi, 0.58, tag, ha="center", va="bottom", fontsize=9,
                        color=INK if tag == "chosen" else INK2,
                        fontweight="bold" if tag == "chosen" else "normal")
        ax.set_xticks(x, labels)
        ax.set_xlim(-0.5, len(pols) - 0.5)
        ax.set_ylim(0.55, 1.45)
        ax.set_title(title, fontsize=10, color=INK, loc="left")
        ax.set_ylabel("Mean wait / B1's" if st is sel["stage1"] else "", fontsize=9, color=INK2)
    axes[0][1].legend(frameon=False, fontsize=8, loc="upper left", labelcolor=INK2, ncol=2)
    axes[0][0].text(0.01, 0.98, "shaded: ties with the lowest score (mean noise band "
                    f"{sel['stage1']['mean_band']:.2f})", transform=axes[0][0].transAxes,
                    fontsize=8, color=INK2, va="top")
    fig.suptitle("Setup score against B1: lower is better", fontsize=11, color=INK,
                 x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(OUT / "fig_scores.png", dpi=150, facecolor=SURFACE)
    plt.close(fig)


def fig_ratios(m: pd.DataFrame, cfg: dict) -> None:
    wls = [w for pat in PATTERNS for w in cfg["workloads"] if w.startswith(pat + "-")]
    ratio = np.array([[m.loc[(w, p), "wait_mean_min"] / m.loc[(w, "B1"), "wait_mean_min"]
                       for w in wls] for p in SETTINGS])
    fig, axes = figure(1, 1, 12, 5.2)
    ax = axes[0][0]
    ax.grid(False)
    norm = TwoSlopeNorm(vcenter=0.0, vmin=math.log(0.5), vmax=math.log(2.0))
    im = ax.imshow(np.log(np.clip(ratio, 0.5, 2.0)), cmap=DIVERGING, norm=norm, aspect="auto")
    for i in range(ratio.shape[0]):
        for k in range(ratio.shape[1]):
            ax.text(k, i, f"{ratio[i, k]:.2f}", ha="center", va="center", fontsize=8,
                    color=INK, fontweight="bold" if SETTINGS[i] == CHOSEN else "normal")
    b1 = [m.loc[(w, "B1"), "wait_mean_min"] for w in wls]
    ax.set_xticks(range(len(wls)), [f"{w.replace('D-', '')}\nB1 {v:.0f} min" for w, v in zip(wls, b1)],
                  fontsize=8)
    ax.set_yticks(range(len(SETTINGS)),
                  [short(p) + ("  (chosen)" if p == CHOSEN else "") for p in SETTINGS], fontsize=9)
    for k in (3, 6, 9):
        ax.axvline(k - 0.5, color=SURFACE, linewidth=3)
    ax.axhline(5.5, color=SURFACE, linewidth=3)
    cb = fig.colorbar(im, ax=ax, fraction=0.025, pad=0.01,
                      ticks=[math.log(v) for v in (0.5, 0.71, 1.0, 1.41, 2.0)])
    cb.ax.set_yticklabels(["0.5", "0.71", "1", "1.41", "2+"], fontsize=8, color=INK2)
    cb.outline.set_visible(False)
    cb.set_label("mean wait / B1's (log scale; blue lower, red higher)", fontsize=8, color=INK2)
    ax.set_title("Mean wait against B1, every A4 setting and workload "
                 "(seed 3: B1 waits of 4-15 min, so its ratios are mostly noise)",
                 fontsize=10, color=INK, loc="left")
    fig.tight_layout()
    fig.savefig(OUT / "fig_ratios.png", dpi=150, facecolor=SURFACE)
    plt.close(fig)


def fig_targeted(fav: dict) -> None:
    s = pd.DataFrame(fav["summary"]).set_index(["policy", "phase", "grouping", "group"])
    fig, axes = figure(1, 2, 12, 5.2)
    x = np.arange(len(SETTINGS))
    for ax, c in zip(axes[0], ("medium", "large")):
        ph = f"active-{c}"
        series = [(("waiting_at_start", "targeted"), f"{c} jobs waiting when a {c} spell began",
                   dict(color=CLASS_COLOR[c], marker="o", markersize=8, linewidth=2)),
                  (("waiting_at_start", "others"), "other jobs waiting when it began",
                   dict(color=INK2, marker="s", markersize=6, linewidth=1.5)),
                  (("mostly_in_phase", "targeted"), f"{c} jobs whose wait was mostly in the spell "
                   "(SPEC §9.6; selects on outcome)",
                   dict(color=CLASS_COLOR[c], marker="o", markersize=6, linewidth=1,
                        markerfacecolor=SURFACE, linestyle=(0, (3, 2))))]
        ax.axhline(1, color=INK2, linewidth=1, linestyle=(0, (4, 3)))
        for key, label, kw in series:
            y = [s.loc[(p, ph) + key, "ratio"] if (p, ph) + key in s.index else np.nan
                 for p in SETTINGS]
            ax.plot(x, y, label=label, markeredgecolor=kw.get("markeredgecolor", kw["color"]),
                    **{k: v for k, v in kw.items() if k != "markeredgecolor"})
            if key == ("waiting_at_start", "targeted"):
                for xi, v in zip(x, y):
                    if not np.isnan(v):
                        ax.annotate(f"{v:.2f}", (xi, v), xytext=(0, 8), textcoords="offset points",
                                    ha="center", fontsize=8, color=INK, zorder=4,
                                    bbox=dict(boxstyle="round,pad=0.15", facecolor=SURFACE,
                                              edgecolor="none", alpha=0.9))
        ax.set_yscale("log")
        ax.set_ylim(0.05, 3)
        ax.set_yticks([0.1, 0.25, 0.5, 1, 2], ["0.1", "0.25", "0.5", "1", "2"])
        ax.minorticks_off()
        ax.set_xticks(x, [short(p).replace(" ", "\n") for p in SETTINGS], fontsize=8)
        ax.set_title(f"{c.capitalize()} spells", fontsize=10, color=INK, loc="left")
        ax.set_ylabel("Mean wait / same jobs under B1" if c == "medium" else "", fontsize=9,
                      color=INK2)
        ax.legend(frameon=False, fontsize=8, loc="upper left", bbox_to_anchor=(0, -0.17),
                  labelcolor=INK2)
    axes[0][1].text(7, 0.3, "loose 60:\nno large spell", fontsize=8, color=INK2, ha="center")
    fig.suptitle("Do the jobs a spell targets wait less than under B1? "
                 "(all 12 workloads, measured days)", fontsize=11, color=INK, x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(OUT / "fig_targeted.png", dpi=150, facecolor=SURFACE)
    plt.close(fig)


def fig_timeline(cfg: dict) -> None:
    bursts = pd.read_csv(ROOT / "results" / "workloads" / "D_bursts.csv")
    fig = plt.figure(figsize=(12, 7))
    fig.patch.set_facecolor(SURFACE)
    gs = fig.add_gridspec(5, 1, height_ratios=[0.35, 3, 0.45, 0.35, 3], hspace=0.12)
    for row, wl in enumerate(("D-alt-s1", "D-over-s1")):
        strip, ax = fig.add_subplot(gs[3 * row]), fig.add_subplot(gs[3 * row + 1])
        style(ax)
        run = ROOT / cfg["run_root"] / wl / CHOSEN
        log = [json.loads(l) for l in (run / "policy" / "controller.jsonl").read_text().splitlines()]
        man = json.loads((ROOT / "workloads" / "traces" / wl / "manifest.json").read_text())
        t0 = cfg["time_start"]["D"] + man["measured_window_s"][0]        # measured start
        hours = lambda t: (t - t0) / 3600
        end_h = (man["measured_window_s"][1] - man["measured_window_s"][0]) / 3600 + man["leadout_hours"]
        log = [r for r in log if hours(r["t_sim"]) <= end_h]
        t = np.array([hours(r["t_sim"]) for r in log])
        for k, r in enumerate(log[:-1]):
            if r["phase"] == "active":
                ax.axvspan(t[k], t[k + 1], color=CLASS_COLOR[r["state"]], alpha=0.22, linewidth=0)
            elif r["phase"] == "stabilizing":
                ax.axvspan(t[k], t[k + 1], color=STABLE_FILL, alpha=0.9, linewidth=0)
        for c in ("medium", "large"):
            y = np.array([r["ratios"].get(c) if r["ratios"].get(c) is not None else np.nan
                          for r in log], dtype=float)
            ax.plot(t, y, color=CLASS_COLOR[c], linewidth=1.6, label=f"{c}: median wait / target")
        ax.axhline(1, color=INK2, linewidth=1, linestyle=(0, (4, 3)))
        for v in (0, 48):
            ax.axvline(v, color=INK2, linewidth=0.8)
        ax.set_xlim(-12, end_h)
        ax.set_ylim(0, 7)
        ax.set_ylabel("Median wait / target", fontsize=9, color=INK2)
        if row == 1:
            ax.set_xlabel("Hours from the start of the measured days (12 h lead-in, 24 h lead-out)",
                          fontsize=9, color=INK2)
        # the pattern: blocks (alt) or bursts (over), colored by size class
        strip.set_xlim(-12, end_h)
        strip.set_ylim(0, 1)
        strip.axis("off")
        b = bursts[(bursts["scenario"] == wl.rsplit("-s", 1)[0]) & (bursts["seed"] == int(wl[-1]))]
        for _, r in b.iterrows():
            cls = ("small" if "small" in r["name"] else "medium" if "medium" in r["name"] else "large")
            strip.add_patch(plt.Rectangle((r["start_h"], 0.15), r["hours"], 0.7,
                                          color=CLASS_COLOR[cls], alpha=0.85, linewidth=0))
        strip.text(-12, 0.5, f"{wl}  pattern", fontsize=9, color=INK, va="center")
        strip.text(24, 0.95, "measured days", fontsize=8, color=INK2, ha="center", va="bottom")
        if row == 1:
            handles = [Patch(color=CLASS_COLOR["medium"], alpha=0.22, label="medium favored"),
                       Patch(color=CLASS_COLOR["large"], alpha=0.22, label="large favored"),
                       Patch(color=STABLE_FILL, label="stabilizing (B1)")]
            lines = ax.get_legend_handles_labels()[0]
            ax.legend(handles=lines + handles, frameon=False, fontsize=8, ncol=5,
                      loc="upper center", bbox_to_anchor=(0.5, -0.22), labelcolor=INK2)
    fig.text(0.01, 0.985, f"{short(CHOSEN)}: the trigger, the spells and the stabilization "
             "periods. Pattern strips: bursts and blocks by size class (small aqua, medium blue, "
             "large orange)", fontsize=10, color=INK, va="top")
    fig.savefig(OUT / "fig_timeline.png", dpi=150, facecolor=SURFACE, bbox_inches="tight")
    plt.close(fig)


def main() -> None:
    cfg = yaml.safe_load(CFG.read_text())
    m = pd.read_csv(OUT / "metrics.csv")
    m = m[(m["role"] == "matrix") & m["ok"].astype(bool)].set_index(["workload", "policy"])
    sel = json.loads((OUT / "selection.json").read_text())
    fav = json.loads((OUT / "favored.json").read_text())
    fig_scores(sel)
    fig_ratios(m, cfg)
    fig_targeted(fav)
    fig_timeline(cfg)
    print("figures ->", sorted(p.name for p in OUT.glob("fig_*.png")))


if __name__ == "__main__":
    main()
