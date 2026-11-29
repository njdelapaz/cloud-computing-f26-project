"""Task 5.3: slice check of the medium-only A4 (SPEC §10.3).

Usage: .venv/bin/python -m sim.phase5_checks [--hours 36] [--analyse-only]

Runs the first --hours of T-shift-s1 (warm start, the 12 h lead-in, then the natural day and
the start of the one-account day) under A4M-tight-120 as config/evaluation_test.yaml defines
it. Passes when controller.summarize does (every tick logged on both sides, every switch
applied, replay exact, run check clean), no tick is in the large state, and at least one
medium spell occurs, so that "only medium spells" is not passed by an idle policy.
Writes results/phase5/a4m_slice_check.json.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
from pathlib import Path

import yaml

from sim.prepare_run import ROOT, prepare_run

CFG = ROOT / "config" / "evaluation_test.yaml"
OUT = ROOT / "results" / "phase5"
RUN = Path("results/phase5/check-a4m")
WL = "T-shift-s1"
POLICY = "A4M-tight-120"
IMAGE = os.environ.get("SLURMSIM_IMAGE", "slurmsim:v03")


def prepare(hours: float, cfg: dict) -> None:
    src = ROOT / "workloads" / "traces" / WL
    lines = [l for l in (src / "events.txt").read_text().splitlines()
             if l.strip() and int(float(l.split()[1])) < hours * 3600]
    ev = OUT / "checks-input" / "a4m_events.txt"
    ev.parent.mkdir(parents=True, exist_ok=True)
    ev.write_text("\n".join(lines) + "\n")
    pol = cfg["policies"][POLICY]
    prepare_run(RUN, ev, src / "accounts.txt", ROOT / "config" / "priority" / f"{pol['priority']}.conf",
                cfg["time_start"]["T"], policy="adaptive",
                triggers=ROOT / "config" / pol["triggers"], trigger_overrides=pol["overrides"])


def check(hours: float) -> dict:
    from controller.summarize import summarize
    res = summarize(RUN, window_h=hours)
    log = [json.loads(l) for l in (ROOT / RUN / "policy" / "controller.jsonl").read_text().splitlines()]
    states = sorted({r["state"] for r in log})
    spells = [s for s in res.get("a4", {}).get("spells", [])]
    medium = [s for s in spells if s["state"] == "medium"]
    params = json.loads((ROOT / RUN / "policy" / "params.json").read_text())
    ok = bool(res["ok"]) and "large" not in states and len(medium) >= 1 \
        and len(medium) == len(spells)
    return {"workload": WL, "policy": POLICY, "hours": hours,
            "params": {k: params[k] for k in ("candidates", "targets_s", "state_config",
                                              "active_s", "stable_s", "min_share", "n_min")},
            **{k: res[k] for k in ("ticks_controller", "ticks_simulator", "command_failures",
                                   "switches_asked", "switches_applied", "applied_matches_asked",
                                   "replay_mismatches", "run_problems", "command_ms_median")},
            "states_seen": states, "medium_spells": len(medium), "spells": spells,
            "time_share_by_phase": res.get("a4", {}).get("time_share_by_phase"),
            "summary_ok": res["ok"], "ok": ok}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--hours", type=float, default=36)
    p.add_argument("--analyse-only", action="store_true", help="reuse the existing run")
    a = p.parse_args()
    cfg = yaml.safe_load(CFG.read_text())
    OUT.mkdir(parents=True, exist_ok=True)
    if not a.analyse_only:
        prepare(a.hours, cfg)
        subprocess.run([str(ROOT / "sim" / "run_sim.sh"), str(RUN), str(cfg["dtstart"])],
                       check=True, env={**os.environ, "SLURMSIM_IMAGE": IMAGE})
    res = check(a.hours)
    (OUT / "a4m_slice_check.json").write_text(json.dumps(res, indent=2, default=str) + "\n")
    print(json.dumps({k: res[k] for k in ("ticks_controller", "switches_applied", "states_seen",
                                          "medium_spells", "replay_mismatches", "ok")}))


if __name__ == "__main__":
    main()
