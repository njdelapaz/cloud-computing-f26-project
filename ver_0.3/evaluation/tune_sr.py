"""Tuning SR-4's large threshold (requested 2026-12-06; SPEC §11.6).

Usage: .venv/bin/python -m evaluation.tune_sr [--config config/evaluation_sr_tune.yaml]

From the config's metrics_out (evaluation/metrics.py --collect), for each candidate (the large
threshold at 8, 12 and 16 h; medium at 4 h, small never promoted) on the initial test's
workloads: the all-class score against the bar W2, scored as W* was (evaluation/starvation.py:
the geometric mean over the judged pairs of workload and class of S_c / S_c(W2)), and its guard
failures against W2. The pick is the lowest score; candidates within the initial test's mean
noise band of it are tied, and a tie goes to fewer guard failures, then to the longer threshold
(the config's order). Also per class the geometric-mean ratio to W2, the tails and mean waits,
and each run's promotions (its controller summary). Writes the config's tune_out.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd
import yaml

from evaluation.starvation import SIZES, choose, gmean, matrix, w_scores

ROOT = Path(__file__).resolve().parents[1]
CFG = ROOT / "config" / "evaluation_sr_tune.yaml"


def class_ratios(scores: dict) -> dict:
    """Per candidate and class, the geometric mean over the workloads of S_c / S_c(W2), over
    the judged workloads."""
    out = {}
    for pol, s in scores.items():
        out[pol] = {q: gmean([w["tail_ratio"][q] for w in s["workloads"].values()
                              if w.get("complete") and w["tail_ratio"][q] is not None])
                    for q in SIZES}
    return out


def promotions(cfg: dict) -> dict:
    out = {}
    for pol in cfg["candidates"]:
        for wl in cfg["workloads"]:
            f = ROOT / cfg["run_root"] / wl / f"{pol}_summary.json"
            if f.exists():
                sr = json.loads(f.read_text()).get("sr", {})
                out.setdefault(pol, {})[wl] = {k: sr.get(k) for k in
                                               ("promoted", "by_class", "promoted_outside_classes",
                                                "planned_start_share")}
    return out


def tune(df: pd.DataFrame, cfg: dict, mean_band: float) -> dict:
    sc = w_scores(df, {**cfg, "bar_candidates": cfg["candidates"]})
    pick = choose(sc, mean_band, cfg["candidates"])
    m = matrix(df)
    pols = [cfg["reference"], *cfg["candidates"]]
    tails = {p: {wl: {q: round(float(m.loc[(wl, p), f"wait_tail_h_{q}"]), 2) for q in SIZES}
                 for wl in cfg["workloads"] if (wl, p) in m.index} for p in pols}
    means = {p: {wl: {q: round(float(m.loc[(wl, p), f"wait_mean_min_{q}"]), 1) for q in SIZES}
                 for wl in cfg["workloads"] if (wl, p) in m.index} for p in pols}
    return {"mean_band": mean_band, "scores": sc, "choice": pick,
            "class_gmean_ratio_to_reference": class_ratios(sc), "tail_h": tails,
            "mean_wait_min": means}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--config", type=Path, default=CFG)
    a = p.parse_args()
    cfg = yaml.safe_load((ROOT / a.config).read_text())
    df = pd.read_csv(ROOT / cfg["metrics_out"])
    band = json.loads((ROOT / cfg["band_from"]).read_text())["noise_bands"]["mean_band"]
    res = tune(df, cfg, band)
    res["promotions"] = promotions(cfg)
    out = ROOT / cfg["tune_out"]
    out.write_text(json.dumps(res, indent=2) + "\n")
    print(f"mean band {band:.2f}")
    for pol in cfg["candidates"]:
        s = res["scores"][pol]
        r = res["class_gmean_ratio_to_reference"][pol]
        print(f"{pol:8s} score {s['score']:.3f}  guard failures {s['guard_failures']}  "
              f"ratios small {r['small']:.2f} medium {r['medium']:.2f} large {r['large']:.2f}")
    print("pick:", res["choice"]["pick"], "-", res["choice"]["why"], "->", out.relative_to(ROOT))


if __name__ == "__main__":
    main()
