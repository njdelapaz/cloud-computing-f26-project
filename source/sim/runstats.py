"""Basic statistics of a finished run from its sacct output (out/slurm_acct.out).

Usage: .venv/bin/python -m sim.runstats RUN_DIR [--step 3600]
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from sim.check_run import mem_mb
from sim.cluster import capacity, nodes as cluster_nodes, run_nodes

ROOT = Path(__file__).resolve().parents[1]


def load_acct(run_dir: Path) -> pd.DataFrame:
    a = pd.read_csv(ROOT / run_dir / "out" / "slurm_acct.out", sep="|")
    a = a[a["JobName"].str.startswith("jobid_", na=False)].copy()
    for c in ["Submit", "Start", "End"]:
        a[c] = pd.to_datetime(a[c]).astype("int64") // 10**9
    a["mem_mb"] = a["ReqMem"].map(mem_mb)
    a["wait_s"] = a["Start"] - a["Submit"]
    return a


def timeline(a: pd.DataFrame, step: int = 3600,
             nodes: dict[str, tuple[int, int]] | None = None) -> pd.DataFrame:
    """Pending jobs and allocated CPU/memory fractions sampled every `step` seconds.

    nodes: node -> (CPUs, memory MB); the 16-node cluster by default."""
    cap_cpu, cap_mem = capacity(nodes or NODES)
    t0 = a["Submit"].min()
    ts = np.arange(t0, a["End"].max() + step, step)
    sub, st, en = (np.sort(a[c].to_numpy()) for c in ["Submit", "Start", "End"])
    pending = np.searchsorted(sub, ts, "right") - np.searchsorted(st, ts, "right")
    run_cpu = np.zeros(len(ts))
    run_mem = np.zeros(len(ts))
    for col, out in [("NCPUS", run_cpu), ("mem_mb", run_mem)]:
        # cumulative sums of allocations starting/ending before each sample time
        o = np.argsort(a["Start"].to_numpy())
        cs = np.concatenate([[0], np.cumsum(a[col].to_numpy()[o])])
        out += cs[np.searchsorted(a["Start"].to_numpy()[o], ts, "right")]
        o = np.argsort(a["End"].to_numpy())
        ce = np.concatenate([[0], np.cumsum(a[col].to_numpy()[o])])
        out -= ce[np.searchsorted(a["End"].to_numpy()[o], ts, "right")]
    return pd.DataFrame({"hour": (ts - t0) / 3600, "pending": pending,
                         "cpu_frac": run_cpu / cap_cpu, "mem_frac": run_mem / cap_mem})


NODES = cluster_nodes()          # the default cluster: n01-n16, 32 CPUs and 128,000 MB each


def _allocated_at(starts, ends, amounts, ts):
    """Sum of `amounts` for intervals [start, end) that contain each time in ts."""
    def cum(times):
        o = np.argsort(times)
        c = np.concatenate([[0.0], np.cumsum(amounts[o])])
        return c[np.searchsorted(times[o], ts, "right")]
    return cum(starts) - cum(ends)


def node_timeline(a: pd.DataFrame, step: int = 300,
                  nodes: dict[str, tuple[int, int]] | None = None) -> pd.DataFrame:
    """Per-node allocated CPU and memory fractions every `step` seconds.

    Returns a long table: t (seconds from first submit), node, cpu, mem, u = (cpu + mem) / 2,
    and the node's CPUs and memory (cap_cpu, cap_mem). nodes: node -> (CPUs, memory MB); the
    16-node cluster by default.
    """
    t0 = a["Submit"].min()
    ts = np.arange(t0, a["End"].max() + step, step)
    rows = []
    for node, (n_cpu, n_mem) in (nodes or NODES).items():
        j = a[a["NodeList"] == node]
        s, e = j["Start"].to_numpy(), j["End"].to_numpy()
        cpu = _allocated_at(s, e, j["NCPUS"].to_numpy(float), ts) / n_cpu
        mem = _allocated_at(s, e, j["mem_mb"].to_numpy(float), ts) / n_mem
        rows.append(pd.DataFrame({"t": ts - t0, "node": node, "cpu": cpu, "mem": mem,
                                  "cap_cpu": n_cpu, "cap_mem": n_mem}))
    out = pd.concat(rows, ignore_index=True)
    out["u"] = (out["cpu"] + out["mem"]) / 2
    return out


def cluster_balance(a: pd.DataFrame, until_s: float | None = None, step: int = 300,
                    from_s: float = 0, nodes: dict[str, tuple[int, int]] | None = None) -> dict:
    """Load balance measured on cluster state: how unevenly the nodes are used.

    At each sample time, sigma = standard deviation across nodes of per-node utilization
    u = (cpu + mem) / 2, and spread = max - min. Reported as time means over [from_s, until_s)
    seconds from the first submission, together with utilization for context: cpu and mem are
    the cluster's allocated shares (weighted by node size, so equal to the node mean when the
    nodes are alike) and util = (cpu + mem) / 2. nodes: the 16-node cluster by default.
    """
    nt = node_timeline(a, step, nodes)
    nt = nt[nt["t"] >= from_s]
    if until_s is not None:
        nt = nt[nt["t"] < until_s]
    nt = nt.assign(cpu_abs=nt["cpu"] * nt["cap_cpu"], mem_abs=nt["mem"] * nt["cap_mem"])
    g = nt.groupby("t")
    if nt["cap_cpu"].nunique() == 1 and nt["cap_mem"].nunique() == 1:
        cpu, mem, util = g["cpu"].mean(), g["mem"].mean(), g["u"].mean()   # alike nodes
    else:
        cpu = g["cpu_abs"].sum() / g["cap_cpu"].sum()
        mem = g["mem_abs"].sum() / g["cap_mem"].sum()
        util = (cpu + mem) / 2
    per_t = pd.DataFrame({"sigma_u": g["u"].std(ddof=0), "spread_u": g["u"].max() - g["u"].min(),
                          "sigma_cpu": g["cpu"].std(ddof=0), "sigma_mem": g["mem"].std(ddof=0),
                          "util": util, "cpu": cpu, "mem": mem})
    return {k: float(v) for k, v in per_t.mean().items()}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("run_dir", type=Path)
    p.add_argument("--step", type=int, default=3600)
    a = p.parse_args()
    acct = load_acct(a.run_dir)
    tl = timeline(acct, a.step, run_nodes(a.run_dir))
    print(f"jobs={len(acct)}  mean wait={acct['wait_s'].mean() / 60:.1f} min  "
          f"p95 wait={acct['wait_s'].quantile(.95) / 3600:.1f} h  "
          f"makespan={(acct['End'].max() - acct['Submit'].min()) / 3600:.1f} h")
    print(tl.iloc[::6].to_string(index=False, float_format=lambda v: f"{v:.2f}"))


if __name__ == "__main__":
    main()
