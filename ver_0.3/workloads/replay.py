"""Real-order replay workloads (2026-12-05): a stretch of the trace thinned onto a cluster.

Usage:  .venv/bin/python -m workloads.replay [WINDOW ...] [--seeds 1 2 3]

For each window in config/replay.yaml and each seed, writes workloads/traces/<window>-s<seed>/
(jobs.parquet, events.txt, accounts.txt, manifest.json, as workloads/build.py does) and the
rows of results/workloads/R_windows.csv and summary.csv.

Unlike the D and T workloads, nothing is moved in time. With t0 the start of the lead-in:
  warmstart  jobs running at t0, submitted at time 0 with their remaining run time and their
             remaining time limit;
  backlog    jobs waiting at t0, submitted backlog_delay_s later, unchanged;
  leadin, measured, leadout
             jobs submitted in [t0, measured start), the measured days, and the lead-out, at
             their real submit times.
Every candidate is kept with probability 1 / keep_one_in, by a seeded draw on its own trace job id,
whatever its segment, so the trace's own busy and quiet hours stay as they were.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from sim import cluster as clusters
from workloads import trace
from workloads.build import (DAY_S, SUMMARY, TRACES, event_line, finalize, git_commit, iso,
                             merge_csv, sha256)
from workloads.classify import classify, load_config

ROOT = trace.ROOT
CONFIG = ROOT / "config" / "replay.yaml"
SEGMENTS = ("warmstart", "backlog", "leadin", "measured", "leadout")
COLS = ["jobid", "state", "account", "user", "partition", "submit", "start", "end", "timelimit",
        "elapsed", "allocmem", "alloccpus", "allocgpus", "started", "hostnames"]


def frame(cfg: dict, window: dict) -> dict[str, int]:
    """Epoch seconds of the lead-in start t0, the measured days [m0, m1) and the end."""
    m0 = int(pd.Timestamp(window["start_utc"]).timestamp())
    m1 = m0 + int(window["measured_days"]) * DAY_S
    return {"t0": m0 - int(cfg["leadin_hours"] * 3600), "m0": m0, "m1": m1,
            "end": m1 + int(cfg["leadout_hours"] * 3600)}


def source_jobs(cfg: dict, fr: dict[str, int], months: list[str] | None = None) -> pd.DataFrame:
    """Filtered trace jobs that can matter to the window: each monthly file holds the jobs that
    ended that month, so the months from t0's on (and one past the end, for late finishers)."""
    big = max(clusters.nodes(cfg["cluster"]).values())
    if months is None:
        first = pd.Timestamp(fr["t0"], unit="s").strftime("%m")
        last = (pd.Timestamp(fr["end"], unit="s") + pd.DateOffset(months=1)).strftime("%m")
        months = [m for m in trace.months() if first <= m <= last]
    df = trace.load(COLS, months)
    df = df[trace.filter_mask(df, tuple(cfg["partitions"]), max_cpus=big[0], max_mem_mb=big[1])]
    # A few hundred jobs a month have started = 1 but no start time (elapsed 0, mostly
    # cancelled): with no start they cannot be placed in time, so they are left out.
    return df[df["start"].notna() & df["submit"].notna()]


def candidates(df: pd.DataFrame, fr: dict[str, int], cfg: dict) -> pd.DataFrame:
    """Every job of the window with its segment, submit offset, run time and limit (seconds).

    The source frame needs the trace columns of COLS (filtered already)."""
    # the trace's time columns load as floats (they can be null before filtering)
    run = trace.runtime_s(df).to_numpy().astype("int64")
    start = df["start"].to_numpy().astype("int64")
    submit = df["submit"].to_numpy().astype("int64")
    end = start + run
    limit = df["timelimit"].to_numpy().astype("int64")
    t0 = fr["t0"]
    seg = np.select(
        [(start < t0) & (end > t0),
         (submit < t0) & (start >= t0),
         (submit >= t0) & (submit < fr["m0"]),
         (submit >= fr["m0"]) & (submit < fr["m1"]),
         (submit >= fr["m1"]) & (submit < fr["end"])],
        list(SEGMENTS), default="")
    warm, back = seg == "warmstart", seg == "backlog"
    out = pd.DataFrame({
        "src_jobid": df["jobid"].astype("int64").to_numpy(),
        "src_state": df["state"].astype(str).to_numpy(),
        "user": df["user"].astype(str).to_numpy(), "account": df["account"].astype(str).to_numpy(),
        "cpus": df["alloccpus"].astype("int64").to_numpy(),
        "mem_mb": df["allocmem"].astype("int64").to_numpy(),
        "segment": seg,
        "submit_s": np.where(warm, 0, np.where(back, int(cfg["backlog_delay_s"]), submit - t0)),
        "runtime_s": np.where(warm, end - t0, run),
        # a running job keeps what is left of its limit; it is never less than its run left
        "timelimit_s": np.where(warm, limit - (t0 - start), limit),
        "source_limit_s": limit,
    })
    out = out[out["segment"] != ""].sort_values("src_jobid", kind="stable").reset_index(drop=True)
    out["class"] = classify(out["cpus"], out["mem_mb"], out["source_limit_s"],
                            load_config(str(ROOT / cfg["classes"])))
    return out


def draw(job_ids, seed: int) -> np.ndarray:
    """A uniform number in [0, 1) per trace job id and seed (splitmix64 of the two).

    It depends on nothing else, so a job's fate does not move when other jobs are filtered
    out, and windows that overlap keep the same jobs for the same seed."""
    with np.errstate(over="ignore"):
        z = np.asarray(job_ids, dtype=np.uint64) + np.uint64(seed) * np.uint64(0x9E3779B97F4A7C15)
        z = z + np.uint64(0x9E3779B97F4A7C15)
        z = (z ^ (z >> np.uint64(30))) * np.uint64(0xBF58476D1CE4E5B9)
        z = (z ^ (z >> np.uint64(27))) * np.uint64(0x94D049BB133111EB)
        z = z ^ (z >> np.uint64(31))
    return (z >> np.uint64(11)).astype(np.float64) * 2.0 ** -53


def keep_rate(cfg: dict) -> float:
    """The keep probability: 1 / keep_one_in, or keep_rate if the config gives that instead."""
    return 1.0 / float(cfg["keep_one_in"]) if "keep_one_in" in cfg else float(cfg["keep_rate"])


def keep(cand: pd.DataFrame, rate: float, seed: int) -> pd.DataFrame:
    """Each candidate kept with probability `rate`, by its own seeded draw (draw)."""
    return cand[draw(cand["src_jobid"].to_numpy(), seed) < rate]


def loads(k: pd.DataFrame, window_s: float, cap: tuple[int, int]) -> dict:
    return {"jobs": int(len(k)), "rho_cpu": float((k["cpus"] * k["runtime_s"]).sum() / (cap[0] * window_s)),
            "rho_mem": float((k["mem_mb"] * k["runtime_s"]).sum() / (cap[1] * window_s))}


def write(df: pd.DataFrame, name: str, seed: int, manifest: dict) -> dict:
    d = TRACES / f"{name}-s{seed}"
    d.mkdir(parents=True, exist_ok=True)
    df.to_parquet(d / "jobs.parquet", index=False)
    (d / "events.txt").write_text("\n".join(event_line(r) for r in df.itertuples()) + "\n")
    pairs = sorted(set(zip(df["account"], df["user"])))
    (d / "accounts.txt").write_text("# account\tuser\n" + "".join(f"{a}\t{u}\n" for a, u in pairs))
    manifest = {**manifest, "associations": len(pairs),
                "sha256": {f: sha256(d / f) for f in ["jobs.parquet", "events.txt", "accounts.txt"]}}
    (d / "manifest.json").write_text(json.dumps(manifest, indent=2, default=float) + "\n")
    return manifest


def build_one(src: pd.DataFrame, cfg: dict, name: str, seed: int) -> dict:
    window = cfg["windows"][name]
    fr = frame(cfg, window)
    cand = candidates(src, fr, cfg)
    kept = keep(cand, keep_rate(cfg), seed)
    df = finalize(kept)
    node_map = clusters.nodes(cfg["cluster"])
    cap = clusters.capacity(node_map)
    lead, days = fr["m0"] - fr["t0"], int(window["measured_days"])
    seg = df["segment"]
    meas = df[seg == "measured"]
    warm = df[seg == "warmstart"]
    manifest = {
        "scenario": name, "seed": seed, "kind": "replay", "built_from_commit": git_commit(),
        "cluster": cfg["cluster"], "cluster_capacity": {"cpus": cap[0], "mem_mb": cap[1]},
        "classes": cfg["classes"], "keep_rate": keep_rate(cfg), "keep_one_in": cfg.get("keep_one_in"),
        "filters": {"partitions": list(cfg["partitions"]), "gpus": 0, "started": 1,
                    "single_node": True, "max_cpus": max(c for c, _ in node_map.values()),
                    "max_mem_mb": max(m for _, m in node_map.values()),
                    "max_timelimit_s": trace.MAX_TIMELIMIT_S},
        "source_window_utc": {"leadin_start": iso(fr["t0"]), "measured": [iso(fr["m0"]), iso(fr["m1"])],
                              "leadout_end": iso(fr["end"])},
        "time_start": fr["t0"],
        "leadin_hours": cfg["leadin_hours"], "measured_days": days,
        "leadout_hours": cfg["leadout_hours"], "backlog_delay_s": cfg["backlog_delay_s"],
        "measured_window_s": [lead, lead + days * DAY_S],
        "jobs": int(len(df)), "users": int(df["user"].nunique()),
        "accounts": int(df["account"].nunique()),
        "candidates": {s: int((cand["segment"] == s).sum()) for s in SEGMENTS},
        "kept": {s: int((seg == s).sum()) for s in SEGMENTS},
        "class_counts": {k: int(v) for k, v in df["class"].value_counts(sort=False).items()},
        "measured_class_counts": {k: int(v) for k, v in meas["class"].value_counts(sort=False).items()},
        "warmstart": {"jobs": int(len(warm)), "cpu_occupancy": float(warm["cpus"].sum() / cap[0]),
                      "mem_occupancy": float(warm["mem_mb"].sum() / cap[1])},
        "backlog": {"jobs": int((seg == "backlog").sum())},
        "leadin": loads(df[seg == "leadin"], lead, cap),
        "measured": loads(meas, days * DAY_S, cap),
        "measured_by_day": [{"day": d, **loads(meas[(meas["submit_s"] - lead) // DAY_S == d], DAY_S, cap)}
                            for d in range(days)],
        "leadout": loads(df[seg == "leadout"], fr["end"] - fr["m1"], cap),
    }
    manifest["achieved"] = {k: manifest["measured"][k] for k in ("rho_cpu", "rho_mem")}
    manifest["achieved"]["rho"] = max(manifest["achieved"].values())
    return write(df, name, seed, manifest)


def summarize(manifests: list[dict]) -> None:
    SUMMARY.mkdir(parents=True, exist_ok=True)
    rows, wins = [], []
    for m in manifests:
        rows.append({"scenario": m["scenario"], "seed": m["seed"], "jobs": m["jobs"],
                     "users": m["users"], "accounts": m["accounts"],
                     "rho_cpu": m["achieved"]["rho_cpu"], "rho_mem": m["achieved"]["rho_mem"],
                     "p": m["keep_rate"], **m["class_counts"]})
        r = {"scenario": m["scenario"], "seed": m["seed"], "cluster": m["cluster"],
             "keep_rate": m["keep_rate"], "measured_start_utc": m["source_window_utc"]["measured"][0]}
        for part in ("warmstart", "leadin", "measured", "leadout"):
            for k, v in m[part].items():
                r[f"{part}_{k}"] = v
        r["backlog_jobs"] = m["backlog"]["jobs"]
        for d in m["measured_by_day"]:
            for k in ("jobs", "rho_cpu", "rho_mem"):
                r[f"day{d['day']}_{k}"] = d[k]
        for size in ("sm", "med", "lg"):
            n = sum(v for c, v in m["measured_class_counts"].items() if c.startswith(size + "-"))
            r[f"measured_{size}_share"] = n / max(1, m["measured"]["jobs"])
        wins.append(r)
    merge_csv(SUMMARY / "summary.csv", rows, ["scenario", "seed"])
    merge_csv(SUMMARY / "R_windows.csv", wins, ["scenario", "seed"])


def build(names: list[str] | None = None, seeds: list[int] | None = None) -> list[dict]:
    cfg = yaml.safe_load(CONFIG.read_text())
    names = names or list(cfg["windows"])
    unknown = [n for n in names if n not in cfg["windows"]]
    if unknown:
        raise SystemExit(f"unknown window(s): {unknown}; known: {list(cfg['windows'])}")
    seeds = seeds or cfg["seeds"]
    manifests = []
    for name in names:
        src = source_jobs(cfg, frame(cfg, cfg["windows"][name]))
        for seed in seeds:
            m = build_one(src, cfg, name, seed)
            manifests.append(m)
            me = m["measured"]
            print(f"{name}-s{seed}: {m['jobs']:,} jobs ({m['kept']}); measured "
                  f"rho_cpu={me['rho_cpu']:.3f} rho_mem={me['rho_mem']:.3f}; warm start "
                  f"cpu {m['warmstart']['cpu_occupancy']:.2f} mem {m['warmstart']['mem_occupancy']:.2f}")
    summarize(manifests)
    return manifests


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("windows", nargs="*")
    p.add_argument("--seeds", type=int, nargs="+")
    a = p.parse_args()
    build(a.windows or None, a.seeds)


if __name__ == "__main__":
    main()
