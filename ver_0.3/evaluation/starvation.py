"""Task 6.6: the initial test of selective reservations (SPEC §11.8, §11.9).

Usage: .venv/bin/python -m evaluation.starvation [--config config/evaluation_sr_initial.yaml]

From the config's metrics_out and accounts_out (evaluation/metrics.py --collect), runs that
passed:
  noise band b_c   per size class, the larger relative range (max - min) / mean of the tail
                   wait S_c over the three runs of the reference (W2) and of the tested setting
                   (SR-4) on the noise workload (R-0303-s1).
  W scores         per bar candidate (W1-W3), the geometric mean over the judged pairs of
                   workload and class of S_c / S_c(W2); a class is judged on a workload when W2's
                   tail wait there is at least calm_limit_h. Also its guard failures against W2.
  W*               the lowest score; candidates whose score is within the mean band of it are
                   tied, and a tie goes to fewer guard failures, then to the milder setting (the
                   config's order).
  SR-4 vs W*       per workload (SPEC §11.9's rule, with the bands above): better (no judged
                   class worse by more than b_c, at least one better by more than b_c, guards
                   hold), worse (a judged class worse by more than b_c, or a guard fails), or
                   neither. Also each class's geometric-mean ratio to W* over the workloads.
  guards           against the bar on the same workload: no class's mean wait more than 25% above
                   it unless the rise is 10 minutes or less; utilization at most 1 point lower;
                   Jain at most 0.05 lower.
Writes results/phase6/initial.json (the choice and the comparison), accounts_initial.json
(every class by account, the bar's and SR-4's side by side) and promotions.json (SR-4's
promotions, by class and account).
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
CFG = ROOT / "config" / "evaluation_sr_initial.yaml"
SIZES = ("small", "medium", "large")


def gmean(v) -> float | None:
    v = [x for x in v if x is not None and not (isinstance(x, float) and math.isnan(x)) and x > 0]
    return float(np.exp(np.mean(np.log(v)))) if v else None


def matrix(df: pd.DataFrame) -> pd.DataFrame:
    """The matrix runs that passed, indexed by (workload, policy)."""
    m = df[(df["role"] == "matrix") & df["ok"].astype(bool)]
    return m.set_index(["workload", "policy"])


def noise_bands(df: pd.DataFrame, cfg: dict) -> dict:
    wl, pols = cfg["noise_workload"], (cfg["reference"], cfg["tested"])
    ok = df[df["ok"].astype(bool) & (df["workload"] == wl)]
    out = {}
    for q in SIZES:
        col = f"wait_tail_h_{q}"
        rr, vals = {}, {}
        for p in pols:
            v = ok.loc[ok["policy"] == p, col].astype(float)
            vals[p] = [round(x, 3) for x in v]
            rr[p] = float((v.max() - v.min()) / v.mean()) if len(v) > 1 and v.mean() > 0 else None
        known = [x for x in rr.values() if x is not None]
        out[q] = {"runs": vals, "relative_range": rr, "band": max(known) if known else None}
    bands = [b["band"] for b in out.values() if b["band"] is not None]
    out["mean_band"] = float(np.mean(bands)) if bands else None
    return out


def guards(test: pd.Series, ref: pd.Series, g: dict) -> dict[str, bool]:
    """True where a guard holds (SPEC §11.9)."""
    out = {}
    for q in SIZES:
        a, b = float(test[f"wait_mean_min_{q}"]), float(ref[f"wait_mean_min_{q}"])
        out[f"wait_{q}"] = bool(a <= b * g["class_wait_ratio"] or a - b <= g["class_wait_floor_min"])
    out["utilization"] = bool(float(test["util"]) >= float(ref["util"]) - g["utilization_drop"])
    out["jain"] = bool(float(test["jain_bsld"]) >= float(ref["jain_bsld"]) - g["jain_drop"])
    return out


def judged(ref: pd.Series, q: str, calm_h: float) -> bool:
    v = ref[f"wait_tail_h_{q}"]
    return bool(not pd.isna(v) and float(v) >= calm_h)


def w_scores(df: pd.DataFrame, cfg: dict) -> dict:
    m = matrix(df)
    ref = cfg["reference"]
    out = {}
    for pol in cfg["bar_candidates"]:
        ratios, fails, per_wl = [], 0, {}
        for wl in cfg["workloads"]:
            if (wl, pol) not in m.index or (wl, ref) not in m.index:
                per_wl[wl] = {"complete": False}
                continue
            t, r = m.loc[(wl, pol)], m.loc[(wl, ref)]
            rq = {q: (float(t[f"wait_tail_h_{q}"]) / float(r[f"wait_tail_h_{q}"])
                      if judged(r, q, cfg["calm_limit_h"]) else None) for q in SIZES}
            gd = guards(t, r, cfg["guards"])
            ratios += [v for v in rq.values() if v is not None]
            fails += sum(not ok for ok in gd.values())
            per_wl[wl] = {"complete": True, "tail_ratio": rq, "guards": gd}
        out[pol] = {"score": gmean(ratios), "judged_pairs": len(ratios), "guard_failures": fails,
                    "workloads": per_wl}
    return out


def choose(scores: dict, mean_band: float, order: list[str]) -> dict:
    """The lowest score, with ties (within mean_band of it) broken by guard failures, then by
    the order (milder first)."""
    scored = {p: s for p, s in scores.items() if s["score"] is not None}
    best = min(scored, key=lambda p: scored[p]["score"])
    lo = scored[best]["score"]
    tied = [p for p in order if p in scored and scored[p]["score"] <= lo * (1 + mean_band)]
    pick = min(tied, key=lambda p: (scored[p]["guard_failures"], order.index(p)))
    return {"lowest_score": best, "tied_with_it": tied, "pick": pick,
            "why": ("lowest score" if tied == [best] else
                    f"tied within the mean band ({mean_band:.2f}) with {tied}; fewer guard failures, then milder")}


def outcome(test: pd.Series, bar: pd.Series, bands: dict, cfg: dict) -> dict:
    """SR-4 against the bar on one workload (SPEC §11.9's rule)."""
    rel, worse, better = {}, [], []
    for q in SIZES:
        if not judged(bar, q, cfg["calm_limit_h"]):
            rel[q] = None
            continue
        b = float(bar[f"wait_tail_h_{q}"])
        rel[q] = float(test[f"wait_tail_h_{q}"]) / b - 1
        if rel[q] > bands[q]["band"]:
            worse.append(q)
        elif rel[q] < -bands[q]["band"]:
            better.append(q)
    gd = guards(test, bar, cfg["guards"])
    failed = [k for k, ok in gd.items() if not ok]
    verdict = ("better" if better and not worse and not failed else
               "worse" if worse or failed else "neither")
    return {"verdict": verdict, "tail_relative": rel, "classes_better": better,
            "classes_worse": worse, "guards_failed": failed,
            "tail_h": {q: float(test[f"wait_tail_h_{q}"]) for q in SIZES},
            "bar_tail_h": {q: float(bar[f"wait_tail_h_{q}"]) for q in SIZES}}


def compare(df: pd.DataFrame, cfg: dict) -> dict:
    df = df.copy()
    df["ok"] = df["ok"].astype(bool)
    bands = noise_bands(df, cfg)
    scores = w_scores(df, cfg)
    choice = choose(scores, bands["mean_band"], cfg["bar_candidates"])
    bar, test = choice["pick"], cfg["tested"]
    m = matrix(df)
    per_wl = {wl: outcome(m.loc[(wl, test)], m.loc[(wl, bar)], bands, cfg)
              for wl in cfg["workloads"] if (wl, test) in m.index and (wl, bar) in m.index}
    ratio = {q: gmean([1 + per_wl[w]["tail_relative"][q] for w in per_wl
                       if per_wl[w]["tail_relative"][q] is not None]) for q in SIZES}
    tails = {p: {wl: {q: round(float(m.loc[(wl, p), f"wait_tail_h_{q}"]), 2) for q in SIZES}
                 for wl in cfg["workloads"] if (wl, p) in m.index}
             for p in [*cfg["bar_candidates"], test]}
    means = {p: {wl: round(float(m.loc[(wl, p), "wait_mean_min"]), 1) for wl in cfg["workloads"]
                 if (wl, p) in m.index} for p in [*cfg["bar_candidates"], test]}
    return {"noise_bands": bands, "w_scores": scores, "choice": choice, "bar": bar,
            "tested": test, "per_workload": per_wl,
            "verdicts": {w: r["verdict"] for w, r in per_wl.items()},
            "class_gmean_ratio_to_bar": ratio, "tail_h": tails, "mean_wait_min": means,
            "runs": {"total": int(len(df)), "ok": int(df["ok"].sum())}}


def accounts_side_by_side(acc: pd.DataFrame, bar: str, test: str) -> dict:
    """Every class by account (SPEC §11.4), the bar's and the tested setting's matrix runs side
    by side, per workload, with the accounts that have a job over 4 h in either first."""
    a = acc[acc["role"] == "matrix"]
    out = {}
    for wl, g in a.groupby("workload"):
        out[wl] = {}
        for q in SIZES:
            x = g[g["qos"] == q]
            cols = ["jobs", "wait_mean_h", "wait_max_h", "jobs_over_4h", "jobs_over_8h"]
            b = x[x["policy"] == bar].set_index("account")[cols]
            t = x[x["policy"] == test].set_index("account")[cols]
            j = b.join(t, lsuffix=f"_{bar}", rsuffix=f"_{test}", how="outer").fillna(0)
            key = j[f"jobs_over_4h_{bar}"] + j[f"jobs_over_4h_{test}"]
            j = j.assign(_k=key, _n=j[f"jobs_{bar}"]).sort_values(["_k", "_n"], ascending=False)
            out[wl][q] = {acc_: {k: (round(float(v), 3) if isinstance(v, float) else int(v))
                                 for k, v in r.drop(["_k", "_n"]).items()}
                          for acc_, r in j.iterrows()}
    return out


def promotion_rows(cfg: dict, test: str, wl: str) -> pd.DataFrame:
    """One row per job the tested setting promoted in its matrix run on wl: its segment, class
    and account, its wait at promotion, the time from promotion to start, and whether it held a
    planned start (a reservation) while promoted and started by it."""
    from sim.runstats import load_acct
    run = Path(cfg["run_root"]) / wl / test
    log = [json.loads(l) for l in (ROOT / run / "policy" / "controller.jsonl").read_text().splitlines()]
    info = pd.read_parquet(ROOT / "workloads" / "traces" / wl / "jobs.parquet").set_index("job_id")
    acct = load_acct(run).set_index("JobName")
    first, planned = {}, {}
    for r in log:
        for k in r.get("promoted_new", []):
            first[k] = (r["t_sim"], r["over_threshold"][k])
        for k, v in r.get("jobs", {}).items():
            if k in first and (v.get("planned_start") or 0) > 0:
                planned.setdefault(k, v["planned_start"])
    rows = []
    for k, (t, waited) in first.items():
        name = f"jobid_{k}"
        j = info.loc[int(k)]
        start = int(acct.loc[name, "Start"]) if name in acct.index else None
        rows.append({"job": int(k), "segment": j["segment"], "qos": j["qos"], "account": j["account"],
                     "waited_at_promotion_h": waited / 3600,
                     "promotion_to_start_h": (start - t) / 3600 if start else None,
                     "planned": k in planned,
                     "started_by_planned": (start <= planned[k] + 60) if (start and k in planned) else None})
    return pd.DataFrame(rows, columns=["job", "segment", "qos", "account", "waited_at_promotion_h",
                                       "promotion_to_start_h", "planned", "started_by_planned"])


def promotions(cfg: dict, test: str) -> dict:
    """SR-4's promotions in its matrix runs (SPEC §11.9): count, per class and account, wait at
    promotion, time from promotion to start, and whether the job started by its planned start."""
    out = {}
    for wl in cfg["workloads"]:
        m = json.loads((ROOT / "workloads" / "traces" / wl / "manifest.json").read_text())
        p = promotion_rows(cfg, test, wl)
        meas = p[p["segment"] == "measured"] if len(p) else p
        days = m["measured_days"]
        out[wl] = {
            "promoted": int(len(p)), "promoted_measured": int(len(meas)),
            "per_measured_day": round(len(meas) / days, 1),
            "by_class": p["qos"].value_counts().to_dict() if len(p) else {},
            "by_account": p["account"].value_counts().to_dict() if len(p) else {},
            "measured_by_class": meas["qos"].value_counts().to_dict() if len(meas) else {},
            "measured_by_account": meas["account"].value_counts().to_dict() if len(meas) else {},
            "waited_at_promotion_h_median": float(p["waited_at_promotion_h"].median()) if len(p) else None,
            "promotion_to_start_h": ({"median": float(p["promotion_to_start_h"].median()),
                                      "p90": float(p["promotion_to_start_h"].quantile(.9)),
                                      "max": float(p["promotion_to_start_h"].max())} if len(p) else None),
            "held_a_planned_start": int(p["planned"].sum()) if len(p) else 0,
            "started_by_planned_start": int(p["started_by_planned"].eq(True).sum()) if len(p) else 0,
        }
    return out


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--config", type=Path, default=CFG)
    a = p.parse_args()
    cfg = yaml.safe_load((ROOT / a.config).read_text())
    out_dir = ROOT / Path(cfg["metrics_out"]).parent
    res = compare(pd.read_csv(ROOT / cfg["metrics_out"]), cfg)
    (out_dir / "initial.json").write_text(json.dumps(res, indent=2) + "\n")
    acc = pd.read_csv(ROOT / cfg["accounts_out"])
    (out_dir / "accounts_initial.json").write_text(
        json.dumps(accounts_side_by_side(acc, res["bar"], res["tested"]), indent=1) + "\n")
    (out_dir / "promotions.json").write_text(json.dumps(promotions(cfg, res["tested"]), indent=1) + "\n")
    b = res["noise_bands"]
    print("noise bands:", {q: round(b[q]["band"], 2) for q in SIZES}, "mean", round(b["mean_band"], 2))
    for pol, s in res["w_scores"].items():
        print(f"  {pol}: score {s['score']:.3f} over {s['judged_pairs']} pairs, guard failures {s['guard_failures']}")
    print("W* =", res["bar"], "-", res["choice"]["why"])
    for wl, r in res["per_workload"].items():
        print(f"  {wl}: SR-4 {r['verdict']}; tail relative {({q: (round(v, 2) if v is not None else None) for q, v in r['tail_relative'].items()})}"
              f"; guards failed {r['guards_failed']}")
    print("class geometric-mean ratio to W*:", {q: (round(v, 2) if v else None) for q, v in res["class_gmean_ratio_to_bar"].items()})
    print("->", (out_dir / "initial.json").relative_to(ROOT))


if __name__ == "__main__":
    main()
