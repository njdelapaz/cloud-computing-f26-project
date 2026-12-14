"""Slice check of a replay workload on its own cluster (2026-12-05).

Usage: .venv/bin/python -m sim.replay_check [--workload R-0229-s1] [--hours 18] [--analyse-only]

Runs the first --hours of a replay workload (workloads/replay.py) under B1 on the cluster its
manifest names, from the real start of its lead-in, then checks:
  - the run check (sim/check_run.py) is clean on that cluster's nodes;
  - no node is ever allocated beyond its CPUs or memory;
  - every job too big for a 64-core, 284,000 MB node ran on a 112-core node;
and reports jobs and allocation by node type over the slice, waits by segment next to the same
jobs' real waits in the trace, and how the warm start was placed.
Writes results/replay/<workload>_slice_check_<hours>h.json.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd

from sim.check_run import check
from sim.cluster import capacity, run_nodes
from sim.prepare_run import ROOT, prepare_run
from sim.runstats import load_acct, node_timeline
from workloads import trace

OUT = ROOT / "results" / "replay"
IMAGE = os.environ.get("SLURMSIM_IMAGE", "slurmsim:v03")
DTSTART = 60


def prepare(wl: str, hours: float) -> tuple[Path, dict]:
    src = ROOT / "workloads" / "traces" / wl
    m = json.loads((src / "manifest.json").read_text())
    lines = [l for l in (src / "events.txt").read_text().splitlines()
             if l.strip() and int(l.split()[1]) < hours * 3600]
    ev = OUT / "checks-input" / f"{wl}_{hours:g}h_events.txt"
    ev.parent.mkdir(parents=True, exist_ok=True)
    ev.write_text("\n".join(lines) + "\n")
    run = Path("results/replay") / f"check-{wl}"
    prepare_run(run, ev, src / "accounts.txt", ROOT / "config/priority/B1.conf",
                m["time_start"], cluster=m["cluster"])
    return run, m


def real_waits(jobs: pd.DataFrame, m: dict) -> pd.Series:
    """Each job's real wait in the trace (start - submit, hours), by trace job id."""
    lo = pd.Timestamp(m["source_window_utc"]["leadin_start"])
    hi = pd.Timestamp(m["source_window_utc"]["leadout_end"]) + pd.DateOffset(months=1)
    months = [x for x in trace.months() if lo.strftime("%m") <= x <= hi.strftime("%m")]
    src = trace.load(["jobid", "submit", "start"], months).set_index("jobid")
    src = src[src.index.isin(jobs["src_jobid"])]
    return (src["start"] - src["submit"]) / 3600


def analyse(run: Path, wl: str, hours: float) -> dict:
    problems = check(run)
    nodes = run_nodes(run)
    a = load_acct(run)
    m = json.loads((ROOT / "workloads" / "traces" / wl / "manifest.json").read_text())
    jobs = pd.read_parquet(ROOT / "workloads" / "traces" / wl / "jobs.parquet")
    jobs = jobs.join(real_waits(jobs, m).rename("real_wait_h"), on="src_jobid")
    a = a.merge(jobs[["name", "segment", "class", "real_wait_h"]], left_on="JobName", right_on="name",
                how="left")
    nt = node_timeline(a, step=60, nodes=nodes)
    over = nt[(nt["cpu"] > 1 + 1e-9) | (nt["mem"] > 1 + 1e-9)]
    sl = nt[nt["t"] < hours * 3600]                      # the slice's own hours, not the drain
    by_t = sl.assign(c=sl["cpu"] * sl["cap_cpu"], mm=sl["mem"] * sl["cap_mem"]).groupby("t")
    small_node = min(nodes.values())
    too_big = a[(a["NCPUS"] > small_node[0]) | (a["mem_mb"] > small_node[1])]
    big_nodes = {n for n, v in nodes.items() if v != small_node}
    a["type"] = a["NodeList"].str[0]
    warm = a[a["segment"] == "warmstart"]
    cap = capacity(nodes)
    w = a["wait_s"] / 3600
    res = {
        "workload": wl, "hours": hours, "cluster_nodes": len(nodes),
        "cluster_capacity": {"cpus": cap[0], "mem_mb": cap[1]},
        "jobs": int(len(a)), "run_problems": problems,
        "node_overcommitted_samples": int(len(over)),
        "jobs_too_big_for_a_small_node": int(len(too_big)),
        "of_them_on_a_large_node": int(too_big["NodeList"].isin(big_nodes).sum()),
        "jobs_by_node_type": a["type"].value_counts().to_dict(),
        "keep_rate": m["keep_rate"],
        "alloc_over_slice": {"cpu": float((by_t["c"].sum() / cap[0]).mean()),
                             "mem": float((by_t["mm"].sum() / cap[1]).mean())},
        "alloc_over_slice_by_node_type": {t: {"cpu": float(g["cpu"].mean()), "mem": float(g["mem"].mean())}
                                          for t, g in sl.assign(type=sl["node"].str[0]).groupby("type")},
        "wait_h": {"mean": float(w.mean()), "median": float(w.median()),
                   "p99": float(w.quantile(.99)), "max": float(w.max())},
        "wait_h_by_segment": {s: {"jobs": int(len(g)),
                                  "sim_mean": float(g["wait_s"].mean() / 3600),
                                  "sim_median": float(g["wait_s"].median() / 3600),
                                  "real_mean": float(g["real_wait_h"].mean()),
                                  "real_median": float(g["real_wait_h"].median())}
                              for s, g in a.groupby("segment")},
        "warmstart": {"jobs": int(len(warm)), "started_within_5_min": int((warm["wait_s"] <= 300).sum()),
                      "max_wait_h": float(warm["wait_s"].max() / 3600) if len(warm) else None},
        "size_share": a["class"].astype(str).str.split("-").str[0].value_counts(normalize=True).round(4).to_dict(),
    }
    res["ok"] = (not problems and res["node_overcommitted_samples"] == 0
                 and res["of_them_on_a_large_node"] == res["jobs_too_big_for_a_small_node"])
    return res


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--workload", default="R-0229-s1")
    p.add_argument("--hours", type=float, default=18)
    p.add_argument("--analyse-only", action="store_true", help="reuse the existing run")
    a = p.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    run = Path("results/replay") / f"check-{a.workload}"
    if not a.analyse_only:
        run, _ = prepare(a.workload, a.hours)
        subprocess.run([str(ROOT / "sim" / "run_sim.sh"), str(run), str(DTSTART)], check=True,
                       env={**os.environ, "SLURMSIM_IMAGE": IMAGE})
    res = analyse(run, a.workload, a.hours)
    (OUT / f"{a.workload}_slice_check_{a.hours:g}h.json").write_text(json.dumps(res, indent=2, default=str) + "\n")
    print(json.dumps({k: res[k] for k in ("jobs", "run_problems", "node_overcommitted_samples",
                                          "jobs_too_big_for_a_small_node", "of_them_on_a_large_node",
                                          "alloc_over_slice", "wait_h_by_segment", "warmstart", "ok")},
                     default=str))


if __name__ == "__main__":
    main()
