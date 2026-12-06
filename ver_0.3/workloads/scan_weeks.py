"""Task 6.7: scan the trace for the week-long test window (SPEC §11.9).

Usage: .venv/bin/python -m workloads.scan_weeks [--out results/workloads/R_week_scan.csv]

Every candidate is seven measured days from a midnight (UTC), with config/replay.yaml's lead-in
and lead-out, thinned at its keep rate onto its cluster. Each job's keep draw depends only on its
own trace id and the seed (workloads/replay.draw), so the scan counts the jobs each seed would
actually keep, as workloads/replay.py would build them.

Eligible: the whole window (lead-in to lead-out) after the holiday week (from Jan 8), outside
March (the initial test's month, R-G; this also leaves out the maintenance week of Mar 11-17),
and ending by Jun 17 (later jobs that ended after June 30 are missing; SPEC §3.3).

Per seed, over the measured jobs: jobs per size class; per class the top account, its share and
the accounts with at least 5 jobs; the large class's median run time and share under 5 min
(R-0303's scan asked for large jobs that do real work); large jobs that fit only a 112-core node
and their accounts (in the initial test a few such jobs from one account decided the large
tail, SPEC §11.8); the top account's share of all core-hours; the offered load (cores or memory, whichever is higher) over the measured
days and on the busiest day; the load running at the warm start; and the trace's own waits.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from sim import cluster as clusters
from workloads import trace
from workloads.build import DAY_S
from workloads.classify import classify, load_config
from workloads.replay import COLS, CONFIG, draw, keep_rate

ROOT = trace.ROOT
H = 3600
FIRST = pd.Timestamp("2024-01-08", tz="UTC").timestamp()
LAST = pd.Timestamp("2024-06-17", tz="UTC").timestamp()
EXCLUDE = [(pd.Timestamp("2024-03-01", tz="UTC").timestamp(), pd.Timestamp("2024-04-01", tz="UTC").timestamp())]


def jobs(cfg: dict) -> pd.DataFrame:
    nodes = clusters.nodes(cfg["cluster"])
    big = max(nodes.values())
    common = min(nodes.values())
    df = trace.load(COLS)
    df = df[trace.filter_mask(df, tuple(cfg["partitions"]), max_cpus=big[0], max_mem_mb=big[1])]
    df = df[df["start"].notna() & df["submit"].notna()]
    run = trace.runtime_s(df).to_numpy().astype("int64")
    out = pd.DataFrame({
        "jobid": df["jobid"].astype("int64").to_numpy(),
        "account": df["account"].astype(str).to_numpy(),
        "submit": df["submit"].to_numpy().astype("int64"),
        "start": df["start"].to_numpy().astype("int64"),
        "run": run,
        "cpus": df["alloccpus"].astype("int64").to_numpy(),
        "mem": df["allocmem"].astype("int64").to_numpy(),
        "limit": df["timelimit"].astype("int64").to_numpy(),
    })
    out["end"] = out["start"] + out["run"]
    out["size"] = pd.Series(classify(out["cpus"], out["mem"], out["limit"],
                                     load_config(str(ROOT / cfg["classes"])))).astype(str).str.split("-").str[0].to_numpy()
    out["big_only"] = (out["cpus"] > common[0]) | (out["mem"] > common[1])
    return out


def per_seed(k: pd.DataFrame, t0: int, m0: int, m1: int, cap: tuple[int, int]) -> dict:
    """The measures of one seed's kept jobs for the window [t0, m0, m1)."""
    meas = k[(k["submit"] >= m0) & (k["submit"] < m1)]
    r = {"jobs": len(meas)}
    for q, c in (("small", "sm"), ("medium", "med"), ("large", "lg")):
        x = meas[meas["size"] == c]
        n = x.groupby("account").size()
        r[f"{q}_n"] = len(x)
        r[f"{q}_top%"] = round(100 * n.max() / len(x), 1) if len(x) else np.nan
        r[f"{q}_top_account"] = n.idxmax() if len(x) else ""
        r[f"{q}_acc5"] = int((n >= 5).sum())
        w = (x["start"] - x["submit"]) / H
        r[f"{q}_real_wait_h"] = round(float(w.mean()), 2) if len(x) else np.nan
        r[f"{q}_real_over4h"] = int((w > 4).sum())
    lg = meas[meas["size"] == "lg"]
    r["large_run_med_h"] = round(float(lg["run"].median() / H), 2) if len(lg) else np.nan
    r["large_under5min%"] = round(100 * float((lg["run"] < 300).mean()), 1) if len(lg) else np.nan
    b = meas[meas["big_only"]]
    r["big_only_n"] = len(b)
    r["big_only_accounts"] = int(b["account"].nunique())
    ch = (meas["cpus"] * meas["run"]).groupby(meas["account"]).sum()
    r["top_account_core_h%"] = round(100 * float(ch.max() / ch.sum()), 1)   # of all measured core-hours
    span = m1 - m0
    cpu = (meas["cpus"] * meas["run"]).sum() / (cap[0] * span)
    mem = (meas["mem"] * meas["run"]).sum() / (cap[1] * span)
    r["load"] = round(float(max(cpu, mem)), 2)
    r["load_binds"] = "cpu" if cpu >= mem else "mem"
    day = (meas["submit"] - m0) // DAY_S
    daily = [max((g["cpus"] * g["run"]).sum() / (cap[0] * DAY_S), (g["mem"] * g["run"]).sum() / (cap[1] * DAY_S))
             for _, g in meas.groupby(day)]
    r["load_peak_day"] = round(float(max(daily)), 2)
    run_t0 = k[(k["start"] < t0) & (k["end"] > t0)]
    r["warm"] = round(float(max(run_t0["cpus"].sum() / cap[0], run_t0["mem"].sum() / cap[1])), 2)
    return r


def starts(lead_in_s: int, lead_out_s: int, days: int = 7, first: float = FIRST, last: float = LAST,
           exclude=EXCLUDE) -> list[int]:
    """The measured starts (UTC midnights) whose whole window [start - lead-in, end + lead-out)
    lies within [first, last] and misses every excluded span."""
    out = []
    m0 = (int(first) + lead_in_s + DAY_S - 1) // DAY_S * DAY_S
    while m0 + days * DAY_S + lead_out_s <= last:
        t0, end = m0 - lead_in_s, m0 + days * DAY_S + lead_out_s
        if not any(t0 < hi and end > lo for lo, hi in exclude):
            out.append(m0)
        m0 += DAY_S
    return out


def scan(cfg: dict, seeds: list[int]) -> pd.DataFrame:
    df = jobs(cfg)
    rate = keep_rate(cfg)
    cap = clusters.capacity(clusters.nodes(cfg["cluster"]))
    kept = {s: df[draw(df["jobid"].to_numpy(), s) < rate] for s in seeds}
    lead_in, lead_out = int(cfg["leadin_hours"] * H), int(cfg["leadout_hours"] * H)
    rows = []
    for m0 in starts(lead_in, lead_out):
        t0, m1 = m0 - lead_in, m0 + 7 * DAY_S
        base = {"start": pd.Timestamp(m0, unit="s").strftime("%Y-%m-%d %a")}
        for s in seeds:
            rows.append({**base, "seed": s, **per_seed(kept[s], t0, m0, m1, cap)})
    return pd.DataFrame(rows)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--out", type=Path, default=Path("results/workloads/R_week_scan.csv"))
    p.add_argument("--seeds", type=int, nargs="+", default=None)
    a = p.parse_args()
    cfg = yaml.safe_load(CONFIG.read_text())
    w = scan(cfg, a.seeds or cfg["seeds"])
    (ROOT / a.out).parent.mkdir(parents=True, exist_ok=True)
    w.to_csv(ROOT / a.out, index=False)
    print(f"{w['start'].nunique()} windows x {w['seed'].nunique()} seeds -> {a.out}")


if __name__ == "__main__":
    main()
