"""Do the adaptive policies shorten waits for the class they favor, while they favor it?

Usage: .venv/bin/python -m evaluation.favored                       Phase 3 (task 3.6)
       .venv/bin/python -m evaluation.favored --config config/evaluation_setup.yaml
                                                                    Phase 4 (task 4.7)
       .venv/bin/python -m evaluation.favored --config config/evaluation_test.yaml
                                                                    Phase 5 (task 5.6)

For every adaptive matrix run, each job's wait [submit, start) is split over the policy's
states (from controller.jsonl; a state holds from the tick that set it to the next switch).
A job's exposure to state s is the share of its wait spent in s; a job that did not wait at
all takes the state at its submit time. Then, per state s in small / medium / large:
  favored  jobs of class s whose wait was mostly (>= 50%) in state s
  others   jobs of the other two classes whose wait was mostly in state s
Each group's mean wait is compared with the same jobs' mean wait in the C0 run of the same
workload (paired by job name). Writes results/phase3/favored.json.

Phase 4 (SPEC §9.6), for every A4 setting against B1 on the same workload, measured-day jobs
only. Each wait is split over A4's phases (active-medium, active-large, stabilizing, armed;
from controller.jsonl, a phase holds from the tick that set it to the next tick). Groups:
  mostly_in_phase    jobs whose wait was mostly (>= 50%) in the phase: during active-c the
                     targeted jobs (class c) and the others; during stabilizing and armed,
                     all jobs. This is SPEC §9.6's grouping. It selects on the outcome: a job
                     the boost started quickly spent most of its short wait in the spell,
                     while one that still waited long did not, so it flatters the boost.
  waiting_at_start   jobs already waiting when a class-c spell began (submit < spell start <
                     start), targeted (class c) and others. Chosen by the queue before the
                     spell, not by how the job fared, so it answers whether the jobs a spell
                     was meant for came out ahead (added in task 4.7).
Per group: jobs, mean wait under A4 and under B1, job-hours saved and lost against B1, and
how many jobs waited less or more. Also, per run, the spells started on the measured days:
per day by state, the class's median wait (w_c) at the trigger and at the return, and the
share of the measured days in each phase. Writes results/phase4/favored.json.

Phase 5 (SPEC §10.5) uses the same method on the test config, for the run's own candidates
(A4M: medium only), with the spell statistics also per kind. Writes results/phase5/favored.json.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from controller.summarize import a4_spells
from evaluation.metrics import NOT_MEASURED, job_table
from sim.prepare_run import load_triggers, resolve_triggers

ROOT = Path(__file__).resolve().parents[1]
EVAL = ROOT / "config" / "evaluation.yaml"
OUT = ROOT / "results" / "phase3"
STATES = ["mix", "small", "medium", "large"]
PHASES = ["active-medium", "active-large", "stabilizing", "armed"]
CANDIDATES = ["medium", "large"]


def exposure(log: list[dict], submit: np.ndarray, start: np.ndarray, states=STATES,
             labels: list[str] | None = None, before: str | None = None) -> pd.DataFrame:
    """Share of each job's wait spent in each state (by submit-time state if it never waited).
    `labels` (one per tick) replace the ticks' states, `before` the label before the first."""
    t = np.array([r["t_sim"] for r in log], dtype=float)
    st = list(labels) if labels is not None else [r["state"] for r in log]
    t = np.concatenate([[min(t[0], submit.min()) - 1], t, [max(t[-1], start.max()) + 1]])
    st = [before if before is not None else log[0]["state_before"]] + st + [st[-1]]
    out = {}
    for s in states:
        dur = np.where(np.array(st[:-1]) == s, np.diff(t), 0.0)
        cum = np.concatenate([[0.0], np.cumsum(dur)])          # time in s up to each t
        out[s] = np.interp(start, t, cum) - np.interp(submit, t, cum)
    df = pd.DataFrame(out)
    waited = start - submit
    at_submit = np.array(st)[np.searchsorted(t, submit, side="right") - 1]
    for s in states:
        df[s] = np.where(waited > 0, df[s] / np.maximum(waited, 1), (at_submit == s).astype(float))
    return df


def analyse(cfg: dict) -> pd.DataFrame:
    rows = []
    root = ROOT / cfg["run_root"]
    for wl in cfg["workloads"]:
        base, _ = job_table(Path(cfg["run_root"]) / wl / "C0", wl)
        base = base.set_index("JobName")["wait_s"]
        for pol, d in cfg["policies"].items():
            if d["kind"] != "adaptive":
                continue
            run = Path(cfg["run_root"]) / wl / pol
            j, _ = job_table(run, wl)
            log = [json.loads(l) for l in (root / wl / pol / "policy" / "controller.jsonl").read_text().splitlines()]
            ex = exposure(log, j["Submit"].to_numpy(float), j["Start"].to_numpy(float))
            j = j.reset_index(drop=True).join(ex)
            j["c0_wait_s"] = j["JobName"].map(base)
            for s in ["small", "medium", "large"]:
                mostly = j[s] >= 0.5
                for group, mask in [("favored", mostly & (j["qos"] == s)),
                                    ("others", mostly & (j["qos"] != s))]:
                    g = j[mask]
                    rows.append({"workload": wl, "scenario": wl.split("-")[0], "policy": pol,
                                 "state": s, "group": group, "jobs": int(len(g)),
                                 "wait_h": float(g["wait_s"].mean() / 3600) if len(g) else np.nan,
                                 "c0_wait_h": float(g["c0_wait_s"].mean() / 3600) if len(g) else np.nan})
    return pd.DataFrame(rows)


def summarize(df: pd.DataFrame) -> pd.DataFrame:
    """Job-weighted means over the seeds, per scenario, policy, state and group."""
    df = df[df["jobs"] > 0].copy()
    df["w"] = df["wait_h"] * df["jobs"]
    df["w0"] = df["c0_wait_h"] * df["jobs"]
    g = df.groupby(["scenario", "policy", "state", "group"])[["jobs", "w", "w0"]].sum()
    g["wait_h"] = g["w"] / g["jobs"]
    g["c0_wait_h"] = g["w0"] / g["jobs"]
    g["change"] = g["wait_h"] / g["c0_wait_h"] - 1
    return g[["jobs", "wait_h", "c0_wait_h", "change"]].reset_index()


def phase_labels(log: list[dict]) -> list[str]:
    """A4 phase after each tick: active-<class>, stabilizing or armed."""
    return [f"active-{r['state']}" if r["phase"] == "active" else r["phase"] for r in log]


def waiting_at_start(spells: list[dict], state: str, submit: np.ndarray,
                     start: np.ndarray) -> np.ndarray:
    """Jobs already waiting when a spell of `state` began."""
    mask = np.zeros(len(submit), dtype=bool)
    for sp in spells:
        if sp["state"] == state:
            mask |= (submit < sp["t_start"]) & (start > sp["t_start"])
    return mask


def group_stats(g: pd.DataFrame) -> dict:
    """A4 waits (wait_s) against the same jobs under B1 (b1_wait_s)."""
    d = (g["b1_wait_s"] - g["wait_s"]).to_numpy(float)
    n = int(len(g))
    return {"jobs": n,
            "wait_h": float(g["wait_s"].mean() / 3600) if n else np.nan,
            "b1_wait_h": float(g["b1_wait_s"].mean() / 3600) if n else np.nan,
            "saved_h": float(d[d > 0].sum() / 3600), "lost_h": float(-d[d < 0].sum() / 3600),
            "better": int((d > 0).sum()), "worse": int((d < 0).sum())}


def a4_groups(j: pd.DataFrame, log: list[dict], spells: list[dict],
              candidates=CANDIDATES) -> list[dict]:
    """The Phase 4 groups of one run (module docstring). `j`: measured jobs with wait_s,
    b1_wait_s, Submit, Start and qos (size class)."""
    sub, st = j["Submit"].to_numpy(float), j["Start"].to_numpy(float)
    ex = exposure(log, sub, st, PHASES, phase_labels(log), "armed")
    rows = []
    for c in [c for c in CANDIDATES if c in candidates]:
        mostly = ex[f"active-{c}"].to_numpy() >= 0.5
        at = waiting_at_start(spells, c, sub, st)
        own = (j["qos"] == c).to_numpy()
        for grouping, m in (("mostly_in_phase", mostly), ("waiting_at_start", at)):
            for group, mask in (("targeted", m & own), ("others", m & ~own)):
                rows.append({"phase": f"active-{c}", "grouping": grouping, "group": group,
                             **group_stats(j[mask])})
    for ph in ("stabilizing", "armed"):
        rows.append({"phase": ph, "grouping": "mostly_in_phase", "group": "all",
                     **group_stats(j[ex[ph].to_numpy() >= 0.5])})
    return rows


def a4_run_spells(log: list[dict], spells: list[dict], lo: float, hi: float,
                  targets_s: dict) -> dict:
    """Spells started in [lo, hi) and the share of [lo, hi) in each phase."""
    days = (hi - lo) / 86400
    labels = phase_labels(log)
    share = dict.fromkeys(PHASES, 0.0)
    for k, r in enumerate(log):
        t0 = r["t_sim"]
        t1 = log[k + 1]["t_sim"] if k + 1 < len(log) else t0
        share[labels[k]] = share.get(labels[k], 0.0) + max(0.0, min(t1, hi) - max(t0, lo))
    out = {f"time_share_{ph}": share[ph] / (hi - lo) for ph in PHASES}
    for c in [c for c in CANDIDATES if c in targets_s]:
        g = [s for s in spells if s["state"] == c and lo <= s["t_start"] < hi]
        trig = [s["wait_at_trigger_s"] for s in g if s.get("wait_at_trigger_s") is not None]
        ret = [s["wait_at_return_s"] for s in g if s.get("wait_at_return_s") is not None]
        pairs = [(s["wait_at_trigger_s"], s["wait_at_return_s"]) for s in g
                 if s.get("wait_at_trigger_s") is not None and s.get("wait_at_return_s") is not None]
        out.update({f"spells_{c}": len(g), f"spells_per_day_{c}": len(g) / days,
                    f"first_chance_{c}": sum(bool(s.get("first_chance")) for s in g),
                    f"target_min_{c}": targets_s[c] / 60,
                    f"wait_at_trigger_min_{c}": [round(w / 60, 1) for w in trig],
                    f"wait_at_return_min_{c}": [round(w / 60, 1) for w in ret],
                    f"return_below_trigger_{c}": sum(b < a for a, b in pairs),
                    f"return_below_target_{c}": sum(b < targets_s[c] for _, b in pairs)})
    return out


def _measured(run_dir: Path, wl: str) -> tuple[pd.DataFrame, float]:
    j, acct = job_table(run_dir, wl)
    return j[~j["segment"].isin(NOT_MEASURED)].copy(), float(acct["Submit"].min())


def _run_ok(run_dir: Path) -> bool:
    done = ROOT / run_dir / "done.json"
    return done.exists() and bool(json.loads(done.read_text()).get("ok"))


def analyse_a4(cfg: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Per run: the job groups (one row each) and the spell statistics (one row)."""
    root = Path(cfg["run_root"])
    adaptive = [p for p, d in cfg["policies"].items() if d["kind"] == "adaptive"]
    rows, spell_rows = [], []
    for wl in cfg["workloads"]:
        if not _run_ok(root / wl / cfg["reference"]):
            continue
        b1, origin = _measured(root / wl / cfg["reference"], wl)
        b1 = b1.set_index("JobName")["wait_s"]
        m = json.loads((ROOT / "workloads" / "traces" / wl / "manifest.json").read_text())
        lo, hi = (origin + x for x in m["measured_window_s"])
        for pol in adaptive:
            run = root / wl / pol
            if not _run_ok(run):
                continue
            d = cfg["policies"][pol]
            trig = resolve_triggers(load_triggers(ROOT / "config" / d["triggers"]), d.get("overrides"))
            j, _ = _measured(run, wl)
            j = j.reset_index(drop=True)
            j["b1_wait_s"] = j["JobName"].map(b1)
            if j["b1_wait_s"].isna().any():
                raise ValueError(f"{run}: jobs missing from the {cfg['reference']} run")
            log = [json.loads(l) for l in (ROOT / run / "policy" / "controller.jsonl").read_text().splitlines()]
            spells = a4_spells(log, log[-1]["t_sim"], trig["persist_ticks"])["spells"]
            key = {"workload": wl, "pattern": wl.rsplit("-s", 1)[0], "policy": pol}
            rows += [{**key, **r} for r in a4_groups(j, log, spells, trig["candidates"])]
            spell_rows.append({**key, **a4_run_spells(log, spells, lo, hi, trig["targets_s"])})
    return pd.DataFrame(rows), pd.DataFrame(spell_rows)


def summarize_a4(df: pd.DataFrame, by: list[str]) -> pd.DataFrame:
    """Sums over the runs (job-weighted means), per `by` + phase, grouping and group."""
    df = df.copy()
    df["w"] = df["wait_h"].fillna(0) * df["jobs"]
    df["w0"] = df["b1_wait_h"].fillna(0) * df["jobs"]
    keys = by + ["phase", "grouping", "group"]
    g = df.groupby(keys, sort=False)[["jobs", "w", "w0", "saved_h", "lost_h", "better", "worse"]].sum()
    g["wait_h"] = g["w"] / g["jobs"].where(g["jobs"] > 0)
    g["b1_wait_h"] = g["w0"] / g["jobs"].where(g["jobs"] > 0)
    g["ratio"] = g["wait_h"] / g["b1_wait_h"]
    g["net_saved_h"] = g["saved_h"] - g["lost_h"]
    return g[["jobs", "wait_h", "b1_wait_h", "ratio", "saved_h", "lost_h", "net_saved_h",
              "better", "worse"]].reset_index()


def summarize_spells(sp: pd.DataFrame) -> dict:
    """Per policy: spells per day (mean over workloads), w_c at trigger and return (median
    over all spells), first-chance and return-below shares, mean time share per phase."""
    out = {}
    for pol, g in sp.groupby("policy", sort=False):
        r = {"workloads": int(len(g))}
        for ph in PHASES:
            r[f"time_share_{ph}"] = float(g[f"time_share_{ph}"].mean())
        for c in CANDIDATES:
            if f"spells_{c}" not in g.columns or g[f"spells_{c}"].isna().all():
                continue
            n = int(g[f"spells_{c}"].sum())
            trig = [w for v in g[f"wait_at_trigger_min_{c}"] for w in v]
            ret = [w for v in g[f"wait_at_return_min_{c}"] for w in v]
            r.update({f"spells_{c}": n, f"spells_per_day_{c}": float(g[f"spells_per_day_{c}"].mean()),
                      f"target_min_{c}": float(g[f"target_min_{c}"].iloc[0]),
                      f"median_wait_at_trigger_min_{c}": float(np.median(trig)) if trig else None,
                      f"median_wait_at_return_min_{c}": float(np.median(ret)) if ret else None,
                      f"share_first_chance_{c}": float(g[f"first_chance_{c}"].sum() / n) if n else None,
                      f"share_return_below_trigger_{c}":
                          float(g[f"return_below_trigger_{c}"].sum() / len(ret)) if ret else None,
                      f"share_return_below_target_{c}":
                          float(g[f"return_below_target_{c}"].sum() / len(ret)) if ret else None})
        out[pol] = r
    return out


def main_a4(cfg: dict) -> None:
    per_run, spells = analyse_a4(cfg)
    summ = summarize_a4(per_run, ["policy"])
    by_pat = summarize_a4(per_run, ["pattern", "policy"])
    out = ROOT / Path(cfg["metrics_out"]).parent / "favored.json"
    doc = __doc__[__doc__.index("Phase 4 (SPEC"):].strip()
    out.write_text(json.dumps({
        "method": doc, "reference": cfg["reference"],
        "summary": summ.round(4).to_dict("records"),
        "by_pattern": by_pat.round(4).to_dict("records"),
        "spells": summarize_spells(spells),
        "spells_by_pattern": {pat: summarize_spells(g) for pat, g in spells.groupby("pattern", sort=False)},
        "per_run": per_run.round(4).to_dict("records"),
        "spells_per_run": spells.round(4).to_dict("records")}, indent=1, default=float) + "\n")
    pd.set_option("display.width", 200)
    view = summ[summ["grouping"] == "waiting_at_start"]
    print(view.round(2).to_string(index=False))
    print(f"-> {out.relative_to(ROOT)}")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--config", type=Path, default=EVAL)
    a = p.parse_args()
    cfg = yaml.safe_load((ROOT / a.config).read_text())
    if cfg.get("reference") == "B1":         # Phases 4-5: A4 against B1 (setup and test configs)
        main_a4(cfg)
        return
    per_run = analyse(cfg)
    summ = summarize(per_run)
    (OUT / "favored.json").write_text(json.dumps({
        "method": __doc__[__doc__.index("For every adaptive"):__doc__.index("Phase 4 (SPEC")].strip(),
        "summary": summ.round(4).to_dict("records"),
        "per_run": per_run.round(4).to_dict("records")}, indent=1) + "\n")
    pd.set_option("display.width", 160)
    print(summ.round(2).to_string(index=False))


if __name__ == "__main__":
    main()
