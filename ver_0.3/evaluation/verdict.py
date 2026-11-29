"""Task 5.6: the five-day tests against B1 and the answer by SPEC §10.6.

Usage: .venv/bin/python -m evaluation.verdict [--config config/evaluation_test.yaml]

From the config's metrics_out (results/phase5/metrics.csv), runs that passed:
  noise band b_k   per kind k (T-nat, T-shift, T-over), the larger relative range
                   (max - min) / mean of mean wait over the three seed-1 runs (matrix, repeat,
                   repeat2) of each repeat policy (B1 and A4M-tight-120).
  pair             per workload, the tested setting's matrix run against B1's: ratio of mean
                   wait, relative difference, and the guards (no size class's mean wait more
                   than 25% higher, utilization at most 1 point lower, Jain at most 0.05 lower).
  judged           a workload is judged when B1's matrix run has a mean wait of at least
                   calm_limit_min (T-E). Calm workloads are reported, not judged.
  effective on k   at least min_judged_seeds judged seeds, and on every judged seed: mean wait
                   below B1's by more than b_k, and the guards hold.
  not worse on k   at least min_judged_seeds judged seeds, and on every judged seed: mean wait
                   within b_k of B1's or better, and the guards hold.
  answer           yes: effective on T-shift and T-over, and not worse on T-nat. partly:
                   effective on one of T-shift and T-over, or on both with T-nat worse. no:
                   otherwise. A kind with too few judged seeds is "not judged"; when the answer
                   would turn on it, the answer says so.
Also reported (not part of the answer): per kind, the geometric mean of the ratios and how many
seeds beat B1 beyond noise; per size class, the ratio of mean waits; per T-shift day, the ratio
of the day's mean wait; and the calm rule read on the mean of B1's seed-1 runs instead of its
matrix run, to show whether that reading changes anything.
Writes results/phase5/comparison.json.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from evaluation.compare import SIZES, guards
from evaluation.select import noise_bands, pattern_of

ROOT = Path(__file__).resolve().parents[1]
CFG = ROOT / "config" / "evaluation_test.yaml"
KINDS = ("T-nat", "T-shift", "T-over")
SHIFT_DAYS = ("nat", "acct", "alt", "over", "nat")


def _gmean(v: list[float]) -> float | None:
    v = [x for x in v if x is not None and not math.isnan(x)]
    return float(np.exp(np.mean(np.log(v)))) if v else None


def pairs(df: pd.DataFrame, cfg: dict, pol: str, bands: dict) -> list[dict]:
    primary, ref, calm = cfg["primary"], cfg["reference"], cfg["calm_limit_min"]
    matrix = df[(df["role"] == "matrix") & df["ok"]].set_index(["workload", "policy"])
    rows = []
    for wl in cfg["workloads"]:
        if (wl, pol) not in matrix.index or (wl, ref) not in matrix.index:
            rows.append({"workload": wl, "kind": pattern_of(wl), "complete": False})
            continue
        v, s = matrix.loc[(wl, pol)], matrix.loc[(wl, ref)]
        band = bands.get(pattern_of(wl), {}).get("band")
        a, b = float(v[primary]), float(s[primary])
        rel = a / b - 1
        gd = guards(v, s, cfg["guards"])
        r = {"workload": wl, "kind": pattern_of(wl), "seed": int(wl.rsplit("-s", 1)[1]),
             "complete": True, primary: a, f"{ref}_{primary}": b, "ratio": a / b,
             "relative": rel, "band": band, "judged": bool(b >= calm),
             "better_beyond_noise": bool(band is not None and rel < -band),
             "within_noise_or_better": bool(band is not None and rel <= band),
             "guards": gd, "guards_hold": all(gd.values()),
             "class_ratio": {q: float(v[f"wait_mean_min_{q}"]) / float(s[f"wait_mean_min_{q}"])
                             for q in SIZES},
             "utilization": [float(v["util"]), float(s["util"])],
             "jain": [float(v["jain_bsld"]), float(s["jain_bsld"])]}
        r["effective_here"] = r["better_beyond_noise"] and r["guards_hold"]
        r["not_worse_here"] = r["within_noise_or_better"] and r["guards_hold"]
        if pattern_of(wl) == "T-shift":
            r["day_ratio"] = {f"day{d}:{SHIFT_DAYS[d]}":
                              float(v[f"wait_mean_min_day{d}"]) / float(s[f"wait_mean_min_day{d}"])
                              for d in range(len(SHIFT_DAYS))}
        rows.append(r)
    return rows


def kind_verdict(rows: list[dict], min_judged: int, judged_key: str = "judged") -> dict:
    complete = bool(rows) and all(r["complete"] for r in rows)
    judged = [r for r in rows if r.get("complete") and r[judged_key]]
    enough = complete and len(judged) >= min_judged
    return {"complete": complete, "judged_seeds": [r["seed"] for r in judged],
            "enough_judged": enough,
            "effective": bool(enough and all(r["effective_here"] for r in judged)),
            "not_worse": (bool(all(r["not_worse_here"] for r in judged)) if enough else None),
            "status": ("not judged" if not enough else
                       "effective" if all(r["effective_here"] for r in judged) else
                       "within noise" if all(r["not_worse_here"] for r in judged) else
                       "not effective"),
            "seeds_not_beyond_noise": [r["seed"] for r in judged if not r["better_beyond_noise"]],
            "seeds_worse_beyond_noise": [r["seed"] for r in judged if r["relative"] > r["band"]],
            "seeds_failing_guards": {r["seed"]: [g for g, ok in r["guards"].items() if not ok]
                                     for r in judged if not r["guards_hold"]}}


def answer(verdict: dict) -> tuple[str, str]:
    sh, ov, nat = (verdict[k] for k in ("T-shift", "T-over", "T-nat"))
    n_eff = int(sh["effective"]) + int(ov["effective"])
    if n_eff == 2:
        if nat["not_worse"] is None:
            return "undetermined", "effective on T-shift and T-over; T-nat not judged"
        return ("yes", "effective on T-shift and T-over, T-nat not worse") if nat["not_worse"] \
            else ("partly", "effective on T-shift and T-over, T-nat worse")
    if n_eff == 1:
        k = "T-shift" if sh["effective"] else "T-over"
        return "partly", f"effective on {k} only"
    return "no", "effective on neither T-shift nor T-over"


def calm_by_mean(df: pd.DataFrame, cfg: dict, rows: list[dict]) -> dict:
    """Sensitivity: judge seed 1 by the mean of B1's three seed-1 runs instead of its matrix run."""
    ref, primary, calm = cfg["reference"], cfg["primary"], cfg["calm_limit_min"]
    alt = []
    for r in rows:
        r = dict(r)
        if r.get("complete") and r["workload"] in cfg["repeats"]["workloads"]:
            v = df[(df["workload"] == r["workload"]) & (df["policy"] == ref) & df["ok"]][primary]
            r["judged_by_mean"] = bool(float(v.mean()) >= calm)
            r["b1_seed1_mean"] = float(v.mean())
        elif r.get("complete"):
            r["judged_by_mean"] = r["judged"]
        alt.append(r)
    out = {}
    for k in KINDS:
        kr = [r for r in alt if r["kind"] == k]
        out[k] = kind_verdict(kr, cfg["min_judged_seeds"], "judged_by_mean")
        out[k]["b1_seed1_mean"] = next((r.get("b1_seed1_mean") for r in kr if "b1_seed1_mean" in r), None)
    ans, why = answer(out)
    return {"verdict": out, "answer": ans, "why": why}


def compare(df: pd.DataFrame, cfg: dict) -> dict:
    df = df.copy()
    df["ok"] = df["ok"].astype(bool)
    bands = noise_bands(df, cfg)
    adaptive = [p for p, d in cfg["policies"].items() if d["kind"] == "adaptive"]
    out = {"primary": cfg["primary"], "reference": cfg["reference"],
           "calm_limit_min": cfg["calm_limit_min"], "min_judged_seeds": cfg["min_judged_seeds"],
           "noise_bands": bands, "policies": {}}
    for pol in adaptive:
        rows = pairs(df, cfg, pol, bands)
        verdict, also = {}, {}
        for k in KINDS:
            kr = [r for r in rows if r["kind"] == k]
            verdict[k] = kind_verdict(kr, cfg["min_judged_seeds"])
            done = [r for r in kr if r["complete"]]
            also[k] = {"gmean_ratio": _gmean([r["ratio"] for r in done]),
                       "gmean_ratio_judged": _gmean([r["ratio"] for r in done if r["judged"]]),
                       "seeds_better_beyond_noise": sum(r["better_beyond_noise"] for r in done),
                       "seeds_worse_beyond_noise": sum(r["relative"] > r["band"] for r in done),
                       "guard_failures": {g: sum(not r["guards"][g] for r in done)
                                          for g in (done[0]["guards"] if done else {})},
                       "class_gmean_ratio": {q: _gmean([r["class_ratio"][q] for r in done])
                                             for q in SIZES}}
        ans, why = answer(verdict)
        out["policies"][pol] = {"answer": ans, "why": why, "verdict": verdict,
                                "also_reported": also, "pairs": rows,
                                "calm_by_seed1_mean": calm_by_mean(df, cfg, rows)}
    images = sorted(df["image_id"].dropna().unique()) if "image_id" in df else []
    out["images"] = images
    out["runs"] = {"total": int(len(df)), "ok": int(df["ok"].sum()),
                   "failed": df.loc[~df["ok"], ["workload", "policy", "role"]].to_dict("records")}
    return out


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--config", type=Path, default=CFG)
    a = p.parse_args()
    cfg = yaml.safe_load((ROOT / a.config).read_text())
    res = compare(pd.read_csv(ROOT / cfg["metrics_out"]), cfg)
    out = ROOT / Path(cfg["metrics_out"]).parent / "comparison.json"
    out.write_text(json.dumps(res, indent=2) + "\n")
    for pol, r in res["policies"].items():
        print(f"{pol}: answer {r['answer']} ({r['why']})")
        for k, v in r["verdict"].items():
            b = res["noise_bands"][k]["band"]
            print(f"  {k:8} band {b:.2f}  judged seeds {v['judged_seeds']}  {v['status']}"
                  f"  gmean ratio {r['also_reported'][k]['gmean_ratio']:.2f}")
        for x in r["pairs"]:
            if x["complete"]:
                print(f"    {x['workload']:11} ratio {x['ratio']:.2f}  judged {x['judged']!s:5}"
                      f"  beyond noise {x['better_beyond_noise']!s:5}  guards "
                      + ",".join(g for g, ok in x["guards"].items() if not ok))
        c = r["calm_by_seed1_mean"]
        print(f"  calm rule on B1's seed-1 mean: answer {c['answer']}; "
              + "; ".join(f"{k} {v['status']} {v['judged_seeds']}" for k, v in c["verdict"].items()))
    print(f"-> {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
