"""Task 6.3: checks of the promotion mechanism (SPEC §11.7).

Usage: .venv/bin/python -m sim.phase6_checks {apply,hookoff,sr,window} [--analyse-only]

  apply    The first 6 h of R-0303-s1 under B1 with bf_min_prio_reserve=1000000, a snapshot
           recorded every minute, and two scheduled events at 600 s: job 1446 (a backlog
           job that waits about 2.6 h under B1) gets priority 2,000,000, and job 1001 (a warm-
           start job, running by then) is asked too. Passes when 1446's priority is set and
           stays set while it waits, it holds a planned start (a backfill reservation) while it
           waits (at least one snapshot sees it waiting), it starts by that planned start, no
           other waiting job holds a planned start, and the request for 1001 is skipped because
           it is not pending.
  hookoff  The first 12 h of R-0303-s1 under W2 with the hook off, twice on the rebuilt image
           and twice on the previous one (slurmsim:v03-phase5). The simulator's runs are not
           exactly repeatable (start times drift by seconds and the drift can cascade), so it
           passes when every job runs in every run and the two images differ from each other
           no more than 1.5 times as much as either differs from itself (mean start shift).
  sr       The whole of R-0303-s1 under SR-4 (config/triggers_SR.yaml). Passes when
           controller.summarize does: every tick logged on both sides, every tick's priorities
           set (or skipped for jobs that had started), replay exact, run check clean. Reports
           the promotions and the share of promoted jobs that held a planned start (R-F).
  window   Task 6.5 trial (R-F): the whole of R-0303-s2 under W2 and under SR-4 with a 7-day
           backfill window (bf_window=10080). Reports run time, the run checks, the waits and
           planned starts of the five 500 GB jobs (4672-4676, which fit only on a 112-core node),
           and each class's tail wait.
Writes results/phase6/{apply,hookoff,sr4,window}_check.json; runs under results/phase6/checks/.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from sim.prepare_run import ROOT, prepare_run

OUT = ROOT / "results" / "phase6"
CHECKS = Path("results/phase6/checks")
WL = "R-0303-s1"
SRC = ROOT / "workloads" / "traces" / WL
NEW_IMAGE = "slurmsim:v03"
OLD_IMAGE = "slurmsim:v03-phase5"
DTSTART = 60
TOP = 2_000_000
TARGET, RUNNING = 1446, 1001


def manifest() -> dict:
    return json.loads((SRC / "manifest.json").read_text())


def cut_events(hours: float, name: str, extra: list[str] = ()) -> Path:
    lines = [l for l in (SRC / "events.txt").read_text().splitlines()
             if l.strip() and int(l.split()[1]) < hours * 3600]
    ev = OUT / "checks-input" / f"{name}_events.txt"
    ev.parent.mkdir(parents=True, exist_ok=True)
    ev.write_text("\n".join(lines + list(extra)) + "\n")
    return ev


def run_sim(run: Path, image: str = NEW_IMAGE) -> None:
    subprocess.run([str(ROOT / "sim" / "run_sim.sh"), str(run), str(DTSTART)], check=True,
                   env={**os.environ, "SLURMSIM_IMAGE": image})


def acct(run: Path) -> pd.DataFrame:
    from sim.runstats import load_acct
    a = load_acct(run)
    a["id"] = a["JobIDRaw"].astype(int)
    return a.set_index("JobName")


# --------------------------------------------------------------------------- apply

def apply_prepare() -> Path:
    run = CHECKS / "apply"
    ev = cut_events(6, "apply", [f"-dt 600 -e set_job_priority | {TARGET} {TOP}",
                                 f"-dt 600 -e set_job_priority | {RUNNING} {TOP}"])
    out = prepare_run(run, ev, SRC / "accounts.txt", ROOT / "config/priority/B1.conf",
                      manifest()["time_start"], policy="adaptive",
                      triggers=ROOT / "config/triggers_SR.yaml", cluster="htc32",
                      trigger_overrides={"promote_after_s": 10 ** 9, "top_priority": 1_000_000})
    # record the snapshot every 5 minutes instead of running the controller
    c_pol = Path("/work") / run / "policy"
    (out / "policy" / "tick.sh").write_text(
        "#!/bin/sh\n# apply test: keep every snapshot; never switch or promote\n"
        f"cd {c_pol} && mkdir -p snapshots && python3 -c \"import json,shutil;"
        "t=json.load(open('state.json'))['t_sim'];shutil.copy('state.json','snapshots/%d.json'%t)\""
        " && printf '{\"t_sim\":0,\"config\":null,\"reason\":\"record\"}' > decision.json\n")
    conf = out / "etc" / "sim.conf"
    conf.write_text(conf.read_text().replace("PolicyTickSeconds = 600", "PolicyTickSeconds = 60"))
    return run


def apply_analyse(run: Path) -> dict:
    from sim.check_run import check
    snaps = sorted((ROOT / run / "policy" / "snapshots").glob("*.json"), key=lambda p: int(p.stem))
    a = acct(run)
    tgt = a.loc[f"jobid_{TARGET}"]
    t_event = int(a["Submit"].min()) + 600     # the first job is submitted at event time 0
    rows, others = [], 0
    for p in snaps:
        s = json.loads(p.read_text())
        t = int(s["t_sim"])
        w = {j["id"]: j for j in s["waiting"]}
        if TARGET in w and t > t_event:
            rows.append({"t": t, "priority": w[TARGET]["priority"],
                         "planned_start": w[TARGET]["planned_start"]})
        if t > t_event:
            others += sum(1 for i, j in w.items() if i != TARGET and j["planned_start"] > 0)
    log = (ROOT / run / "out" / "slurmctld.log").read_text(errors="replace")
    planned = [r["planned_start"] for r in rows if r["planned_start"] > 0]
    b1 = acct(Path("results/replay/check-R-0303-s1"))
    res = {
        "job": TARGET, "snapshots": len(snaps), "snapshots_while_waiting": len(rows),
        "priority_after_event": sorted({r["priority"] for r in rows}),
        "held_a_planned_start": bool(planned),
        "first_planned_start": min(planned) if planned else None,
        "started": int(tgt["Start"]), "wait_h": float(tgt["wait_s"] / 3600),
        "wait_h_under_b1": float(b1.loc[f"jobid_{TARGET}", "wait_s"] / 3600),
        "other_waiting_jobs_with_a_planned_start": others,
        "event_log_set": f"scheduled priority job {TARGET} -> {TOP} set" in log,
        "event_log_skipped_running": f"scheduled priority job {RUNNING} -> {TOP} skipped" in log,
        "run_problems": check(run),
    }
    res["started_by_planned_start"] = (res["first_planned_start"] is None
                                       or res["started"] <= res["first_planned_start"] + 60)
    res["ok"] = bool(rows and res["priority_after_event"] == [TOP] and res["event_log_set"]
                     and res["event_log_skipped_running"] and res["started_by_planned_start"]
                     and res["other_waiting_jobs_with_a_planned_start"] == 0
                     and res["held_a_planned_start"] and not res["run_problems"])
    return res


# --------------------------------------------------------------------------- hook off

HOOKOFF = {"new": NEW_IMAGE, "new2": NEW_IMAGE, "old": OLD_IMAGE, "old2": OLD_IMAGE}


def hookoff_runs() -> dict[str, tuple[Path, str]]:
    return {k: (CHECKS / f"hookoff-{k}", img) for k, img in HOOKOFF.items()}


def hookoff_prepare() -> dict[str, tuple[Path, str]]:
    ev = cut_events(12, "hookoff")
    runs = hookoff_runs()
    for run, _ in runs.values():
        prepare_run(run, ev, SRC / "accounts.txt", ROOT / "config/priority/W2.conf",
                    manifest()["time_start"], cluster="htc32")
    return runs


def _diff(x: pd.DataFrame, y: pd.DataFrame) -> dict:
    j = x[["Start", "NodeList"]].join(y[["Start", "NodeList"]], rsuffix="_y", how="outer")
    d = (j["Start"] - j["Start_y"]).abs()
    return {"jobs_in_both": int(d.notna().sum()), "jobs_missing": int(d.isna().sum()),
            "start_within_1s": float((d <= 1).mean()), "start_diff_max_s": float(d.max()),
            "start_diff_mean_s": float(d.mean()), "same_node": float((j["NodeList"] == j["NodeList_y"]).mean())}


def hookoff_analyse(runs: dict) -> dict:
    from sim.check_run import check
    a = {k: acct(r) for k, (r, _) in runs.items()}
    pairs = {"new_vs_new2": ("new", "new2"), "old_vs_old2": ("old", "old2"),
             "new_vs_old": ("new", "old"), "new_vs_old2": ("new", "old2"),
             "new2_vs_old": ("new2", "old"), "new2_vs_old2": ("new2", "old2")}
    res = {k: _diff(a[x], a[y]) for k, (x, y) in pairs.items()}
    res["mean_wait_min"] = {k: float(v["wait_s"].mean() / 60) for k, v in a.items()}
    res["run_problems"] = {k: check(r) for k, (r, _) in runs.items()}
    within = max(res["new_vs_new2"]["start_diff_mean_s"], res["old_vs_old2"]["start_diff_mean_s"], 1.0)
    across = [res[k]["start_diff_mean_s"] for k in ("new_vs_old", "new_vs_old2", "new2_vs_old", "new2_vs_old2")]
    res["within_image_mean_shift_s"], res["across_images_mean_shift_s"] = within, float(np.mean(across))
    res["ok"] = bool(all(res[k]["jobs_missing"] == 0 for k in pairs)
                     and not any(res["run_problems"].values())
                     and res["across_images_mean_shift_s"] <= 1.5 * within)
    return res


# --------------------------------------------------------------------------- SR-4

def sr_prepare() -> Path:
    run = CHECKS / "sr4"
    prepare_run(run, SRC / "events.txt", SRC / "accounts.txt", ROOT / "config/priority/B1.conf",
                manifest()["time_start"], policy="adaptive",
                triggers=ROOT / "config/triggers_SR.yaml", cluster="htc32")
    return run


def sr_analyse(run: Path) -> dict:
    from controller.summarize import summarize
    s = summarize(run, window_h=84)
    keep = ("ticks_controller", "ticks_simulator", "command_failures", "replay_mismatches",
            "run_problems", "known_simulator_issues", "command_ms_median", "sr", "ok")
    res = {k: s[k] for k in keep}
    res["replay_mismatches"] = len(s["replay_mismatches"])
    return res


WINDOW = ["bf_window=10080"]
BIG = [f"jobid_{i}" for i in range(4672, 4677)]


def window_runs() -> dict[str, Path]:
    return {"W2": CHECKS / "window-W2", "SR-4": CHECKS / "window-SR-4"}


def window_prepare() -> dict[str, Path]:
    src = ROOT / "workloads" / "traces" / "R-0303-s2"
    t0 = json.loads((src / "manifest.json").read_text())["time_start"]
    runs = window_runs()
    prepare_run(runs["W2"], src / "events.txt", src / "accounts.txt", ROOT / "config/priority/W2.conf",
                t0, cluster="htc32", scheduler_params=WINDOW)
    prepare_run(runs["SR-4"], src / "events.txt", src / "accounts.txt", ROOT / "config/priority/B1.conf",
                t0, policy="adaptive", triggers=ROOT / "config/triggers_SR.yaml", cluster="htc32",
                scheduler_params=WINDOW)
    return runs


def window_analyse(runs: dict[str, Path], real_s: dict) -> dict:
    import yaml
    from controller.summarize import summarize
    from evaluation.metrics import measured_jobs, run_metrics
    from sim.check_run import check
    cfg = yaml.safe_load((ROOT / "config/evaluation_sr_initial.yaml").read_text())
    res = {"scheduler_parameters": WINDOW}
    for name, run in runs.items():
        a = acct(run)
        big = a.loc[[j for j in BIG if j in a.index]]
        jobs = measured_jobs(run, "R-0303-s2", cfg["metrics"])
        m = run_metrics(run, "R-0303-s2", cfg, jobs)
        r = {"real_min": real_s.get(name), "run_problems": check(run),
             "big_jobs_wait_h": [round(float(w) / 3600, 2) for w in big["wait_s"]],
             "big_jobs_nodes": sorted(set(big["NodeList"])),
             "mean_wait_min": float(m["wait_mean_min"]),
             "tail_h": {q: round(m[f"wait_tail_h_{q}"], 2) for q in ("small", "medium", "large")},
             "util": round(m["util"], 3)}
        if name == "SR-4":
            s = summarize(run, window_h=84)
            r["summary_ok"], r["sr"] = s["ok"], s["sr"]
            log = [json.loads(l) for l in (ROOT / run / "policy" / "controller.jsonl").read_text().splitlines()]
            first = next((x for x in log if "4672" in x.get("jobs", {})), None)
            if first:
                r["big_jobs_planned_at_promotion"] = {k: v["planned_start"] for k, v in first["jobs"].items()
                                                      if k in ("4672", "4673", "4674", "4675", "4676")}
            later = [x for x in log if "4672" in x.get("jobs", {})]
            r["big_jobs_distinct_planned_starts"] = [len({v["planned_start"] for k, v in x["jobs"].items()
                                                         if k.startswith("467")}) for x in later[1:4]]
        res[name] = r
    res["ok"] = bool(all(not res[k]["run_problems"] for k in runs) and res["SR-4"].get("summary_ok"))
    return res


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("check", choices=["apply", "hookoff", "sr", "window"])
    p.add_argument("--analyse-only", action="store_true", help="reuse the existing runs")
    a = p.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if a.check == "apply":
        run = CHECKS / "apply"
        if not a.analyse_only:
            run = apply_prepare()
            run_sim(run)
        res, name = apply_analyse(run), "apply"
    elif a.check == "hookoff":
        runs = hookoff_runs()
        if not a.analyse_only:
            runs = hookoff_prepare()
            with ThreadPoolExecutor(4) as ex:
                list(ex.map(lambda v: run_sim(*v), runs.values()))
        res, name = hookoff_analyse(runs), "hookoff"
    elif a.check == "window":
        import time
        runs, real = window_runs(), {}
        if not a.analyse_only:
            runs = window_prepare()

            def go(item):
                k, run = item
                t = time.time()
                run_sim(run)
                real[k] = round((time.time() - t) / 60, 1)
            with ThreadPoolExecutor(2) as ex:
                list(ex.map(go, runs.items()))
        res, name = window_analyse(runs, real), "window"
    else:
        run = CHECKS / "sr4"
        if not a.analyse_only:
            run = sr_prepare()
            run_sim(run)
        res, name = sr_analyse(run), "sr4"
    (OUT / f"{name}_check.json").write_text(json.dumps(res, indent=2, default=str) + "\n")
    print(json.dumps(res, indent=1, default=str)[:3000])


if __name__ == "__main__":
    main()
