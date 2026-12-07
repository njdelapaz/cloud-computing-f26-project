"""Task 6.8: analysis of the tests (SPEC §11.9).

Usage: .venv/bin/python -m evaluation.sr_tests [--config config/evaluation_sr_test_R0405.yaml]

From the config's metrics_out and accounts_out (evaluation/metrics.py --collect), runs that
passed, on the test window's three seeds:
  the answer       each tested SR policy (`tested`, then `also_tested`) against the bar W* by the
                   §11.9 workload rule of evaluation/starvation.py: noise bands from the seed-1
                   runs of W* and of that policy; a class judged where W*'s tail wait is at least
                   calm_limit_h; better / worse / neither on each seed; the answer is yes if
                   better on every seed, partly if on some, no if on none.
  the baseline     W* and each tested policy against B1 by the same rule, with B1 in W*'s place
                   (judged where B1's tail is at least calm_limit_h, guards against B1) and the
                   same bands: each tested policy's own, and for W* the first tested policy's
                   (the answer's). Reported beside the answer; it does not change it.
  the variants     the policies in `variants` (reservations limited by class, requested
                   2026-12-06: W2-NS, SR-4L12-NS) against W* and B1 by the same rule, with their
                   own bands; reported beside the answer.
  the record       the policies in `record` (the earlier SR-4, every class at 4 h) against W*
                   and B1, by the same rule with their own bands; reported only.
  scores           each policy's all-class score against W* and against B1, as W* was chosen:
                   the geometric mean over the judged pairs of workload and class of S_c / S_c(ref),
                   with its guard failures.
  extras           per policy, seed and class: tail, 99th percentile, longest wait, jobs over 4 h
                   and 8 h, mean wait, Jain over accounts and the top account's share of the jobs
                   over 4 h; utilization, Jain and mean wait over all.
Writes to the metrics_out folder: comparison.json (the above), days_test.csv (the week day by
day: per policy, seed, class and measured day, the jobs submitted that day, their mean wait,
tail wait and jobs over 4 h), accounts_test.json (every class by account: B1's, W*'s and each SR
policy's and each variant's side by side) and promotions_test.json (each adaptive policy's
promotions, also by class).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from evaluation.metrics import measured_jobs, tail_mean
from evaluation.starvation import SIZES, gmean, matrix, noise_bands, outcome, promotion_rows, promotions, w_scores

ROOT = Path(__file__).resolve().parents[1]
CFG = ROOT / "config" / "evaluation_sr_test_R0405.yaml"
EXTRA_CLASS = ["wait_tail_h", "wait_p99_h", "wait_max_h", "jobs_over_4h", "jobs_over_8h", "wait_mean_min",
               "jain_accounts_bsld", "top_account_over_share"]
EXTRA_RUN = ["util", "jain_bsld", "wait_mean_min"]


def tested(cfg: dict) -> list[str]:
    return [cfg["tested"], *cfg.get("also_tested", [])]


def variants(cfg: dict) -> list[str]:
    return list(cfg.get("variants", []))


def shown(cfg: dict) -> list[str]:
    """B1, W*, the tested policies and the variants: those with days, accounts and figures."""
    return [cfg["baseline"], cfg["bar"], *tested(cfg), *variants(cfg)]


def baseline_bands(res: dict) -> dict[str, dict[str, float]]:
    """From analyse()'s result: each policy's noise band per class, as the rule applies it
    against B1 (each policy's own; for W*, the first tested policy's)."""
    out = {}
    for key in ("answers", "variants_against_bar", "record_against_bar"):
        for p, r in res[key].items():
            out[p] = {q: r["noise_bands"][q]["band"] for q in SIZES}
    out[res["bar"]] = out[res["tested"][0]]
    return out


def answer(verdicts: dict) -> str:
    """SPEC §11.9: yes if better on every seed, partly if on one or more, no if on none."""
    n = sum(v == "better" for v in verdicts.values())
    return "yes" if verdicts and n == len(verdicts) else "partly" if n else "no"


def against(m: pd.DataFrame, cfg: dict, test: str, ref: str, bands: dict) -> dict:
    """test against ref on every workload with both (the §11.9 workload rule), and each class's
    geometric-mean ratio of S_c to ref's over the workloads where it is judged."""
    per = {wl: outcome(m.loc[(wl, test)], m.loc[(wl, ref)], bands, cfg)
           for wl in cfg["workloads"] if (wl, test) in m.index and (wl, ref) in m.index}
    ratio = {q: gmean([1 + r["tail_relative"][q] for r in per.values() if r["tail_relative"][q] is not None])
             for q in SIZES}
    verdicts = {wl: r["verdict"] for wl, r in per.items()}
    return {"tested": test, "reference": ref, "complete": len(per) == len(cfg["workloads"]),
            "verdicts": verdicts, "better_on": sum(v == "better" for v in verdicts.values()),
            "class_gmean_ratio": ratio, "per_workload": per}


def extras(m: pd.DataFrame, cfg: dict, pols: list[str]) -> dict:
    out = {}
    for p in pols:
        for wl in cfg["workloads"]:
            if (wl, p) not in m.index:
                continue
            r = m.loc[(wl, p)]
            cls = {q: {c: _num(r.get(f"{c}_{q}")) for c in EXTRA_CLASS if f"{c}_{q}" in r.index} for q in SIZES}
            out.setdefault(p, {})[wl] = {**{c: _num(r[c]) for c in EXTRA_RUN if c in r.index}, "class": cls}
    return out


def _num(v):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return None
    return round(float(v), 4)


def analyse(df: pd.DataFrame, cfg: dict) -> dict:
    df = df.copy()
    df["ok"] = df["ok"].astype(bool)
    m = matrix(df)
    bar, base = cfg["bar"], cfg["baseline"]
    tests, vars_, record = tested(cfg), variants(cfg), cfg.get("record", [])
    bands = {t: noise_bands(df, {**cfg, "reference": bar, "tested": t}) for t in [*tests, *vars_, *record]}
    answers = {}
    for t in tests:
        a = against(m, cfg, t, bar, bands[t])
        answers[t] = {"answer": answer(a["verdicts"]) if a["complete"] else None,
                      "noise_bands": bands[t], **a}
    var = {}
    for v in vars_:
        a = against(m, cfg, v, bar, bands[v])
        var[v] = {"answer": answer(a["verdicts"]) if a["complete"] else None, "noise_bands": bands[v], **a}
    baseline = {bar: against(m, cfg, bar, base, bands[tests[0]]),
                **{t: against(m, cfg, t, base, bands[t]) for t in [*tests, *vars_, *record]}}
    rec = {}
    for r in record:
        a = against(m, cfg, r, bar, bands[r])
        rec[r] = {"answer": answer(a["verdicts"]) if a["complete"] else None, "noise_bands": bands[r], **a}
    pols = [base, bar, *tests, *vars_, *record]
    scores = {ref: {p: {k: s[k] for k in ("score", "judged_pairs", "guard_failures")}
                    for p, s in w_scores(df, {**cfg, "reference": ref,
                                              "bar_candidates": [x for x in pols if x != ref]}).items()}
              for ref in (bar, base)}
    return {"bar": bar, "baseline": base, "tested": tests, "variants": vars_, "record": record,
            "answers": answers, "variants_against_bar": var, "against_baseline": baseline,
            "record_against_bar": rec,
            "scores": scores, "extras": extras(m, cfg, pols),
            "runs": {"total": int(len(df)), "ok": int(df["ok"].sum()),
                     "by_policy": {p: int((df["policy"] == p).sum()) for p in pols}}}


def days(cfg: dict, pols: list[str]) -> pd.DataFrame:
    """The week day by day: per policy, workload, class and measured day (by submission), the
    jobs submitted that day, their mean wait, tail wait and jobs over 4 h (matrix runs)."""
    st = cfg["metrics"]["starvation"]
    rows = []
    for wl in cfg["workloads"]:
        for p in pols:
            run = ROOT / cfg["run_root"] / wl / p
            if not (run / "out" / "slurm_acct.out").exists():
                continue
            j, _ = measured_jobs(run, wl, cfg["metrics"])
            for (q, d), g in j.groupby(["qos", "day"]):
                w = g["wait_s"] / 3600
                rows.append({"workload": wl, "policy": p, "qos": q, "day": int(d), "jobs": int(len(g)),
                             "wait_mean_min": float(w.mean() * 60),
                             "wait_tail_h": tail_mean(w, st["tail_frac"], st["tail_min_jobs"]),
                             "jobs_over_4h": int((w > 4).sum())})
    return pd.DataFrame(rows, columns=["workload", "policy", "qos", "day", "jobs", "wait_mean_min",
                                       "wait_tail_h", "jobs_over_4h"])


def accounts_side_by_side(acc: pd.DataFrame, pols: list[str]) -> dict:
    """Every class by account (SPEC §11.4) for the matrix runs of pols, side by side per workload;
    accounts with more jobs over 4 h across the policies first, then more jobs."""
    a = acc[(acc["role"] == "matrix") & acc["policy"].isin(pols)]
    cols = ["jobs", "wait_mean_h", "wait_max_h", "jobs_over_4h", "jobs_over_8h"]
    out = {}
    for wl, g in a.groupby("workload"):
        out[wl] = {}
        for q in SIZES:
            x = g[g["qos"] == q]
            key = x.groupby("account").agg(over=("jobs_over_4h", "sum"), n=("jobs", "max"))
            order = key.sort_values(["over", "n"], ascending=False).index
            per = {}
            for acc_ in order:
                rows = x[x["account"] == acc_].set_index("policy")
                per[acc_] = {p: ({c: (round(float(rows.loc[p, c]), 3) if c.startswith("wait") else int(rows.loc[p, c]))
                                  for c in cols} if p in rows.index else None) for p in pols}
            out[wl][q] = per
    return out


def promotions_by_class(cfg: dict, test: str) -> dict:
    """promotions() for one SR policy, with the wait at promotion and the time from promotion to
    start also by class."""
    base = promotions(cfg, test)
    for wl in cfg["workloads"]:
        p = promotion_rows(cfg, test, wl)
        base[wl]["class"] = {
            q: {"promoted": int(len(g)),
                "waited_at_promotion_h_median": float(g["waited_at_promotion_h"].median()),
                "promotion_to_start_h": {"median": float(g["promotion_to_start_h"].median()),
                                         "p90": float(g["promotion_to_start_h"].quantile(.9)),
                                         "max": float(g["promotion_to_start_h"].max())},
                "started_by_planned_start": int(g["started_by_planned"].eq(True).sum())}
            for q, g in p.groupby("qos")} if len(p) else {}
    return base


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--config", type=Path, default=CFG)
    a = p.parse_args()
    cfg = yaml.safe_load((ROOT / a.config).read_text())
    out = ROOT / Path(cfg["metrics_out"]).parent
    res = analyse(pd.read_csv(ROOT / cfg["metrics_out"]), cfg)
    (out / "comparison.json").write_text(json.dumps(res, indent=2) + "\n")
    pols = shown(cfg)
    days(cfg, pols).round(4).to_csv(out / "days_test.csv", index=False)
    acc = pd.read_csv(ROOT / cfg["accounts_out"])
    (out / "accounts_test.json").write_text(json.dumps(accounts_side_by_side(acc, pols), indent=1) + "\n")
    (out / "promotions_test.json").write_text(
        json.dumps({t: promotions_by_class(cfg, t) for t in pols
                    if cfg["policies"][t]["kind"] == "adaptive"}, indent=1) + "\n")
    for t, r in res["answers"].items():
        b = r["noise_bands"]
        print(f"{t} vs {res['bar']}: answer {r['answer']}; verdicts {r['verdicts']}; bands "
              f"{ {q: round(b[q]['band'], 2) for q in SIZES} }; class ratio "
              f"{ {q: (round(v, 2) if v else None) for q, v in r['class_gmean_ratio'].items()} }")
    for t, r in res["variants_against_bar"].items():
        print(f"variant {t} vs {res['bar']}: answer {r['answer']}; verdicts {r['verdicts']}; class ratio "
              f"{ {q: (round(v, 2) if v else None) for q, v in r['class_gmean_ratio'].items()} }")
    for t, r in res["against_baseline"].items():
        print(f"{t} vs {res['baseline']}: {r['verdicts']}; class ratio "
              f"{ {q: (round(v, 2) if v else None) for q, v in r['class_gmean_ratio'].items()} }")
    for t, r in res["record_against_bar"].items():
        print(f"record {t} vs {res['bar']}: answer {r['answer']}; verdicts {r['verdicts']}")
    for ref, s in res["scores"].items():
        print(f"scores vs {ref}:", {k: (round(v['score'], 3), v['guard_failures']) for k, v in s.items()})
    print("->", [f.relative_to(ROOT).as_posix() for f in (out / "comparison.json", out / "days_test.csv",
                                                          out / "accounts_test.json", out / "promotions_test.json")])


if __name__ == "__main__":
    main()
