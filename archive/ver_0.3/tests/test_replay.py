"""The htc32 cluster and the real-order replay workloads (2026-12-05). No Docker needed."""
import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

from sim import cluster
from workloads import replay, trace
from workloads.classify import load_config

ROOT = Path(__file__).resolve().parents[1]
CFG = yaml.safe_load((ROOT / "config/replay.yaml").read_text())
HOUR = 3600


# --------------------------------------------------------------------------- clusters

def test_sim16_renders_the_old_node_lines():
    about, lines = cluster.conf_lines("sim16")
    assert lines.splitlines() == [
        "NodeName=n[01-16] CPUs=32 Sockets=2 CoresPerSocket=16 ThreadsPerCore=1 RealMemory=128000 State=UNKNOWN",
        "PartitionName=normal Nodes=n[01-16] Default=YES DefMemPerCPU=4000 MaxTime=7-00:00:00 State=UP"]
    assert len(cluster.nodes("sim16")) == 16 and cluster.capacity(cluster.nodes("sim16")) == (512, 2_048_000)


def test_htc32_is_six_a_nodes_and_two_b_nodes():
    n = cluster.nodes("htc32")
    assert sorted(n) == [f"a0{i}" for i in range(1, 7)] + ["b01", "b02"]
    assert n["a03"] == (64, 284_000) and n["b02"] == (112, 574_000)
    assert cluster.capacity(n) == (608, 2_852_000)
    _, lines = cluster.conf_lines("htc32")
    assert "PartitionName=normal Nodes=a[01-06],b[01-02] " in lines
    assert cluster.nodes_from_conf(lines) == n


@pytest.mark.parametrize("text, names", [
    ("n[01-03]", ["n01", "n02", "n03"]), ("a[01-02,05],b1", ["a01", "a02", "a05", "b1"]),
    ("x7", ["x7"]), ("p[8-10]", ["p8", "p9", "p10"])])
def test_hostlist_expansion(text, names):
    assert cluster.expand(text) == names


def test_prepare_run_renders_the_chosen_cluster():
    from sim.prepare_run import prepare_run
    run = Path("results/_test/htc32")
    try:
        out = prepare_run(run, ROOT / "sim/smoke/events.txt", ROOT / "sim/smoke/accounts.txt",
                          ROOT / "config/priority/B1.conf", cluster="htc32")
        conf = (out / "etc/slurm.conf").read_text()
        assert "@" not in "".join(l for l in conf.splitlines() if not l.startswith("#"))
        assert conf.count("\nNodeName=") == 2 and "n[01-16]" not in conf
        assert cluster.run_nodes(run) == cluster.nodes("htc32")
    finally:
        shutil.rmtree(ROOT / "results/_test")
    assert cluster.run_nodes(Path("results/_test/none")) == cluster.nodes("sim16")


def test_cluster_balance_weights_nodes_by_size():
    from sim.runstats import cluster_balance
    nodes = {"a01": (64, 284_000), "b01": (112, 574_000)}
    # one job fills a01's CPUs for the whole window; b01 is empty
    a = pd.DataFrame({"NodeList": ["a01"], "Start": [0], "End": [1000], "Submit": [0],
                      "NCPUS": [64], "mem_mb": [0.0]})
    b = cluster_balance(a, until_s=1000, step=100, nodes=nodes)
    assert b["cpu"] == pytest.approx(64 / 176)       # weighted, not (1 + 0) / 2
    assert b["util"] == pytest.approx(64 / 176 / 2)
    assert b["sigma_u"] == pytest.approx(0.25)        # u = 0.5 and 0 on the two nodes


# --------------------------------------------------------------------------- filter and classes

def test_filter_caps_follow_the_largest_node():
    df = pd.DataFrame({"partition": ["htc", "htc", "htc", "hpc"], "allocgpus": [0] * 4,
                       "started": [1] * 4, "allocmem": [574_000, 574_001, 200_000, 1000],
                       "hostnames": ["b01"] * 4, "alloccpus": [112, 1, 113, 1],
                       "timelimit": [60] * 4})
    m = trace.filter_mask(df, ("htc", "flash"), max_cpus=112, max_mem_mb=574_000)
    assert m.tolist() == [True, False, False, False]
    assert not trace.filter_mask(df).iloc[0]          # the default caps are still 32 / 128,000


def test_htc_classes_are_fractions_of_the_64_core_node():
    from workloads.classify import classify
    cfg = load_config(str(ROOT / "config/classes_htc.yaml"))
    c = classify([4, 5, 16, 17, 64, 112, 1], [17_750, 1000, 71_000, 1000, 284_000, 574_000, 17_751],
                 [3600] * 7, cfg)
    assert list(c) == ["sm-short", "med-short", "med-short", "lg-short", "lg-short", "lg-short",
                       "med-short"]


# --------------------------------------------------------------------------- replay

def source(rows):
    base = {"state": "completed", "account": "acc1", "user": "u1", "partition": "htc",
            "alloccpus": 1, "allocmem": 4000, "allocgpus": 0, "started": 1, "hostnames": "a001"}
    df = pd.DataFrame([{**base, **r} for r in rows])
    df["jobid"] = np.arange(1, len(df) + 1)
    return df


def test_segments_and_the_warm_start():
    cfg = {**CFG, "leadin_hours": 12, "leadout_hours": 24, "backlog_delay_s": 60}
    m0 = 1_000_000
    fr = {"t0": m0 - 12 * HOUR, "m0": m0, "m1": m0 + 48 * HOUR, "end": m0 + 72 * HOUR}
    t0 = fr["t0"]
    df = source([
        # running at t0: started 2 h before, runs 5 h of a 10 h limit
        {"submit": t0 - 3 * HOUR, "start": t0 - 2 * HOUR, "elapsed": 5 * HOUR, "timelimit": 10 * HOUR},
        # waiting at t0
        {"submit": t0 - HOUR, "start": t0 + HOUR, "elapsed": 600, "timelimit": 3600},
        {"submit": t0 + 10, "start": t0 + 20, "elapsed": 60, "timelimit": 600},        # lead-in
        {"submit": m0 + 5, "start": m0 + 5, "elapsed": 60, "timelimit": 600},          # measured
        {"submit": fr["m1"] + 5, "start": fr["m1"] + 9, "elapsed": 60, "timelimit": 600},  # lead-out
        {"submit": fr["end"], "start": fr["end"], "elapsed": 60, "timelimit": 600},    # after
        {"submit": t0 - 5 * HOUR, "start": t0 - 4 * HOUR, "elapsed": HOUR, "timelimit": HOUR},  # ended
    ])
    c = replay.candidates(df, fr, cfg).set_index("src_jobid")
    assert c["segment"].to_dict() == {1: "warmstart", 2: "backlog", 3: "leadin", 4: "measured",
                                      5: "leadout"}
    assert (c.loc[1, "submit_s"], c.loc[1, "runtime_s"], c.loc[1, "timelimit_s"]) == (0, 3 * HOUR, 8 * HOUR)
    assert (c.loc[2, "submit_s"], c.loc[2, "runtime_s"], c.loc[2, "timelimit_s"]) == (60, 600, 3600)
    assert c.loc[3, "submit_s"] == 10 and c.loc[4, "submit_s"] == 12 * HOUR + 5
    assert c.loc[1, "class"] == "sm-med"       # classed by its own limit (10 h), not what is left
    for col in ("submit_s", "runtime_s", "timelimit_s"):
        assert c[col].dtype == np.int64        # whole seconds, so events.txt has no '.0'


def test_keep_rate_is_seeded_and_close_to_the_rate():
    cand = pd.DataFrame({"src_jobid": np.arange(1_000_000, 1_100_000)})
    a = replay.keep(cand, 0.04, 1)
    assert len(a) == pytest.approx(4000, rel=0.05)
    assert a["src_jobid"].tolist() == replay.keep(cand, 0.04, 1)["src_jobid"].tolist()
    assert set(a["src_jobid"]) != set(replay.keep(cand, 0.04, 2)["src_jobid"])
    # a job's fate is its own: dropping other jobs keeps the rest of the sample
    b = replay.keep(cand[cand["src_jobid"] % 3 != 0], 0.04, 1)
    assert set(b["src_jobid"]) == {j for j in a["src_jobid"] if j % 3 != 0}
    u = replay.draw(cand["src_jobid"], 1)
    assert 0 <= u.min() and u.max() < 1 and abs(u.mean() - 0.5) < 0.005


def test_frame_of_a_window():
    fr = replay.frame(CFG, {"start_utc": "2024-03-20T00:00:00Z", "measured_days": 2})
    m0 = int(pd.Timestamp("2024-03-20T00:00:00Z").timestamp())
    assert fr == {"t0": m0 - 12 * HOUR, "m0": m0, "m1": m0 + 48 * HOUR, "end": m0 + 72 * HOUR}


BUILT_R = sorted(p.parent for p in (ROOT / "workloads/traces").glob("R-*-s*/manifest.json"))


def test_keep_one_in_sets_the_rate():
    assert replay.keep_rate({"keep_one_in": 28}) == pytest.approx(1 / 28)
    assert replay.keep_rate({"keep_rate": 0.04}) == 0.04


@pytest.mark.skipif(not BUILT_R, reason="no replay workload built")
@pytest.mark.parametrize("d", BUILT_R, ids=lambda d: d.name)
def test_built_replay_workload(d):
    m = json.loads((d / "manifest.json").read_text())
    j = pd.read_parquet(d / "jobs.parquet")
    assert m["jobs"] == len(j) == sum(m["kept"].values())
    assert set(j.loc[j.segment == "warmstart", "submit_s"]) == {0}
    assert set(j.loc[j.segment == "backlog", "submit_s"]) == {CFG["backlog_delay_s"]}
    assert (j["runtime_s"] <= j["timelimit_min"] * 60).all()
    assert j["cpus"].max() <= 112 and j["mem_mb"].max() <= 574_000
    assert ".0 " not in (d / "events.txt").read_text()
    meas = j[j.segment == "measured"]
    lo, hi = m["measured_window_s"]
    assert meas["submit_s"].between(lo, hi - 1).all()
    assert m["keep_rate"] == pytest.approx(replay.keep_rate(CFG))
    assert 0.5 < m["achieved"]["rho"] < 1.3          # measured days, at the configured rate


# --------------------------------------------------------------------------- Phase 6 policies

def test_sr_m4_promotes_only_medium_jobs_at_4_hours():
    from sim.prepare_run import prepare_run
    from controller.policy import Memory, Params, decide
    run = Path("results/_test/srm4")
    try:
        out = prepare_run(run, ROOT / "sim/smoke/events.txt", ROOT / "sim/smoke/accounts.txt",
                          ROOT / "config/priority/B1.conf", policy="adaptive",
                          triggers=ROOT / "config/triggers_SR_M4.yaml", cluster="htc32")
        params = json.loads((out / "policy/params.json").read_text())
        conf = (out / "etc/slurm.conf").read_text().splitlines()
        assert [l for l in conf if l.startswith("SchedulerParameters=")] == \
            [f"SchedulerParameters=bf_min_prio_reserve={params['top_priority']}"]
        assert params["promote_classes"] == ["medium"] and params["promote_after_s"] == 14400
        p = Params.from_dict(params)
        d, _ = decide(0, {}, Memory(state="base"), p, job_qos={"1": "small", "2": "medium", "3": "large"},
                      over_threshold={"1": 14400, "2": 14400, "3": 50000})
        assert d.promoted_new == ["2"]
    finally:
        shutil.rmtree(ROOT / "results/_test")


def test_sr_run_reserves_only_for_promoted_jobs():
    from sim.prepare_run import prepare_run
    run = Path("results/_test/sr")
    try:
        out = prepare_run(run, ROOT / "sim/smoke/events.txt", ROOT / "sim/smoke/accounts.txt",
                          ROOT / "config/priority/B1.conf", policy="adaptive",
                          triggers=ROOT / "config/triggers_SR.yaml", cluster="htc32")
        conf = (out / "etc/slurm.conf").read_text().splitlines()
        params = json.loads((out / "policy/params.json").read_text())
        assert [l for l in conf if l.startswith("SchedulerParameters=")] == \
            [f"SchedulerParameters=bf_min_prio_reserve={params['top_priority']}"]
        assert params["signal"] == "starvation"
        assert params["promote_after_s"] == {"medium": 14400, "large": 43200}   # 4 h and 12 h
        assert params["top_priority"] > 13_000           # above any B1 priority
        assert params["promote_classes"] == ["medium", "large"]   # small never promoted
    finally:
        shutil.rmtree(ROOT / "results/_test")


@pytest.mark.parametrize("name, weight, max_age", [("W1", 10000, "1-0"), ("W2", 10000, "0-8"),
                                                   ("W3", 20000, "0-4")])
def test_wait_time_weights_change_only_the_age_keys(name, weight, max_age):
    pr = ROOT / "config/priority"
    conf = (pr / f"{name}.conf").read_text().splitlines()
    b1 = (pr / "B1.conf").read_text().splitlines()
    assert f"PriorityWeightAge={weight}" in conf
    assert [l for l in conf if l.startswith("Priority") and "Age" not in l] == \
        [l for l in b1 if l.startswith("Priority") and "Age" not in l]
    static = dict(l.split("=", 1) for l in (pr / f"{name}.static").read_text().splitlines()
                  if l and not l.startswith("#"))
    b1s = dict(l.split("=", 1) for l in (pr / "B1.static").read_text().splitlines()
               if l and not l.startswith("#"))
    assert static["PriorityMaxAge"] == max_age
    assert {k: v for k, v in static.items() if k != "PriorityMaxAge"} == \
        {k: v for k, v in b1s.items() if k != "PriorityMaxAge"}


def test_batch_takes_replay_start_and_cluster_from_the_workload():
    from sim.batch import run_settings
    cfg = yaml.safe_load((ROOT / "config/evaluation_sr_initial.yaml").read_text())
    if not (ROOT / "workloads/traces/R-0303-s1/manifest.json").exists():
        pytest.skip("R-0303-s1 not built")
    m = json.loads((ROOT / "workloads/traces/R-0303-s1/manifest.json").read_text())
    assert run_settings(cfg, "R-0303-s1") == (m["time_start"], "htc32")
    with pytest.raises(ValueError, match="built for cluster htc32"):
        run_settings({**cfg, "cluster": "sim16"}, "R-0303-s1")
    old = yaml.safe_load((ROOT / "config/evaluation_test.yaml").read_text())
    if (ROOT / "workloads/traces/T-nat-s1/manifest.json").exists():
        assert run_settings(old, "T-nat-s1") == (old["time_start"]["T"], "sim16")


def test_scheduler_parameters_share_one_line_with_sr():
    from sim.prepare_run import prepare_run
    try:
        for name, kw in [("sr", {"policy": "adaptive", "triggers": ROOT / "config/triggers_SR.yaml"}),
                         ("w2", {})]:
            pr = "B1" if name == "sr" else "W2"
            out = prepare_run(Path(f"results/_test/{name}"), ROOT / "sim/smoke/events.txt",
                              ROOT / "sim/smoke/accounts.txt", ROOT / f"config/priority/{pr}.conf",
                              cluster="htc32", scheduler_params=["bf_window=10080"], **kw)
            lines = [l for l in (out / "etc/slurm.conf").read_text().splitlines()
                     if l.startswith("SchedulerParameters=")]
            want = ("SchedulerParameters=bf_window=10080,bf_min_prio_reserve=1000000" if name == "sr"
                    else "SchedulerParameters=bf_window=10080")
            assert lines == [want]
    finally:
        shutil.rmtree(ROOT / "results/_test")



def test_no_reserve_sets_the_small_qos_threshold():
    from sim.prepare_run import NO_RESERVE_PRIORITY, sacctmgr_script
    pairs = [("account1", "user1")]
    s = sacctmgr_script(pairs, {"small": 0, "medium": 0, "large": 0}, no_reserve=["small"]).splitlines()
    assert f"add qos name=small Priority=0 MinPrioThresh={NO_RESERVE_PRIORITY}" in s
    assert "add qos name=medium Priority=0" in s and "add qos name=large Priority=0" in s
    assert "list qos format=Name,Priority,MinPrioThres" in s
    plain = sacctmgr_script(pairs, {"small": 0, "medium": 0, "large": 0})
    assert "MinPrioThresh" not in plain
    with pytest.raises(ValueError, match="unknown QOS"):
        sacctmgr_script(pairs, {"small": 0}, no_reserve=["tiny"])


def test_reservations_limited_by_class_runs():
    """W2-NS: W2 with small jobs never reserving. SR-4L12-NS: SR-4L12's promotion without
    bf_min_prio_reserve, so medium and large jobs reserve from submission and small never.
    SR-4L8-NS: the same with large jobs promoted at 8 h."""
    from sim.prepare_run import prepare_run
    cfg = yaml.safe_load((ROOT / "config/evaluation_sr_test_R0405.yaml").read_text())
    try:
        for name in ("W2-NS", "SR-4L12-NS", "SR-4L8-NS", "SR-4L12"):
            pol = cfg["policies"][name]
            kw = {"policy": "adaptive", "triggers": ROOT / "config" / pol["triggers"]} \
                if pol["kind"] == "adaptive" else {}
            out = prepare_run(Path(f"results/_test/{name}"), ROOT / "sim/smoke/events.txt",
                              ROOT / "sim/smoke/accounts.txt", ROOT / f"config/priority/{pol['priority']}.conf",
                              cluster="htc32", scheduler_params=cfg["scheduler_parameters"],
                              no_reserve=pol.get("no_reserve"),
                              reserve_promoted_only=pol.get("reserve_promoted_only", True),
                              trigger_overrides=pol.get("overrides"), **kw)
            sched = [l for l in (out / "etc/slurm.conf").read_text().splitlines()
                     if l.startswith("SchedulerParameters=")]
            qos = (out / "etc/sacctmgr.script").read_text()
            assert ("MinPrioThresh=1000000" in qos) == name.endswith("-NS")
            assert qos.count("MinPrioThresh") == (1 if name.endswith("-NS") else 0)
            want = "bf_window=10080" + (",bf_min_prio_reserve=1000000" if name == "SR-4L12" else "")
            assert sched == [f"SchedulerParameters={want}"]
        params = json.loads((ROOT / "results/_test/SR-4L12-NS/policy/params.json").read_text())
        assert params["promote_classes"] == ["medium", "large"]
        assert params["promote_after_s"] == {"medium": 14400, "large": 43200}
        params = json.loads((ROOT / "results/_test/SR-4L8-NS/policy/params.json").read_text())
        assert params["promote_after_s"] == {"medium": 14400, "large": 28800}
    finally:
        shutil.rmtree(ROOT / "results/_test")


# --------------------------------------------------------------------------- week scan (task 6.7)
def test_week_scan_starts_keep_the_whole_window_eligible():
    from workloads import scan_weeks as sw
    day = 86_400
    s = sw.starts(12 * HOUR, 24 * HOUR)
    first, last = pd.Timestamp(s[0], unit="s"), pd.Timestamp(s[-1], unit="s")
    assert all(m % day == 0 for m in s)                       # UTC midnights
    assert first == pd.Timestamp("2024-01-09")                # lead-in starts on or after Jan 8
    assert s[-1] + 8 * day <= sw.LAST                          # lead-out ends by Jun 17
    assert last == pd.Timestamp("2024-06-09")
    lo, hi = sw.EXCLUDE[0]                                     # March: no window touches it
    assert all(m + 8 * day <= lo or m - 12 * HOUR >= hi for m in s)
    assert pd.Timestamp("2024-02-22").timestamp() in s         # its lead-out ends Mar 1 00:00
    assert pd.Timestamp("2024-02-23").timestamp() not in s
    assert pd.Timestamp("2024-04-01").timestamp() not in s     # its lead-in starts Mar 31
    assert pd.Timestamp("2024-04-02").timestamp() in s
    assert pd.Timestamp("2024-04-05").timestamp() in s         # R-0405


def test_week_scan_starts_with_a_toy_calendar():
    from workloads import scan_weeks as sw
    day = 86_400
    s = sw.starts(0, 0, days=2, first=0, last=10 * day, exclude=[(4 * day, 5 * day)])
    assert s == [d * day for d in (0, 1, 2, 5, 6, 7, 8)]       # [2d, 4d) ends as the exclusion begins
