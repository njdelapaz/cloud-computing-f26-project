"""Tests for the workload builder (task 1.5).

Unit tests use synthetic jobs. The output tests check the built scenarios in
workloads/traces/ and are skipped when they have not been built
(.venv/bin/python -m workloads.build).
"""
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from workloads import build
from workloads.classify import classify

ROOT = Path(__file__).resolve().parents[1]
TRACES = ROOT / "workloads" / "traces"
WEEK = 7 * 86400


def synthetic(n=20000, seed=0):
    rng = np.random.default_rng(seed)
    cpus = rng.choice([1, 2, 4, 8, 16, 32], n, p=[.6, .15, .1, .08, .05, .02])
    mem = (cpus * rng.choice([1000, 4000, 8000], n)).clip(max=128000)
    limit = rng.choice([3600, 36000, 200000], n)
    runtime = (limit * rng.random(n)).astype(int) + 1
    df = pd.DataFrame({"cpus": cpus, "mem_mb": mem, "timelimit_s": limit, "runtime_s": runtime})
    df["class"] = classify(df["cpus"], df["mem_mb"], df["timelimit_s"])
    df["cpu_s"] = df["cpus"] * df["runtime_s"]
    df["mem_s"] = df["mem_mb"] * df["runtime_s"]
    return df


def load_of(df, window=WEEK):
    return build.rho(df["cpu_s"].sum(), df["mem_s"].sum(), window)


def test_thin_hits_target():
    df = synthetic()
    full = load_of(df)
    kept, p = build.thin(df, np.random.default_rng(1), full * 0.3, WEEK)
    assert abs(load_of(kept) / (full * 0.3) - 1) < 0.02
    assert 0.2 < p < 0.4                      # roughly the kept fraction


def test_thin_is_deterministic_per_seed():
    df = synthetic()
    a, _ = build.thin(df, np.random.default_rng(5), load_of(df) * 0.5, WEEK)
    b, _ = build.thin(df, np.random.default_rng(5), load_of(df) * 0.5, WEEK)
    c, _ = build.thin(df, np.random.default_rng(6), load_of(df) * 0.5, WEEK)
    assert a.index.equals(b.index)
    assert not a.index.equals(c.index)


def test_thin_quota_and_base_load():
    df = synthetic()
    full = load_of(df)
    kept, _ = build.thin(df, np.random.default_rng(2), full * 0.1, WEEK, quota=50)
    counts = kept["class"].value_counts()
    avail = df["class"].value_counts()
    for cls, n in avail.items():
        assert counts.get(cls, 0) >= min(50, n)
    # With half the target already present as base load, about half as much is kept.
    half = full * 0.2 * build.CAP_MEM * WEEK
    k2, _ = build.thin(df, np.random.default_rng(3), full * 0.4, WEEK, base_mem_s=half,
                       base_cpu_s=0)
    assert load_of(k2) < full * 0.4


def test_thin_empty_and_short_supply():
    df = synthetic(100)
    kept, _ = build.thin(df, np.random.default_rng(0), 100.0, WEEK)   # unreachable target
    assert len(kept) == len(df)
    kept, p = build.thin(df.iloc[:0], np.random.default_rng(0), 0.5, WEEK)
    assert len(kept) == 0 and p == 0.0


# --------------------------------------------------------------------------- built outputs

BUILT = sorted(TRACES.glob("*-s*/manifest.json")) if TRACES.exists() else []
needs_build = pytest.mark.skipif(not BUILT, reason="scenarios not built")


def scenario_dirs(prefix=""):
    return [m.parent for m in BUILT if m.parent.name.startswith(prefix)]


@needs_build
@pytest.mark.parametrize("d", scenario_dirs(), ids=lambda d: d.name)
def test_built_scenario_is_valid(d):
    m = json.loads((d / "manifest.json").read_text())
    for f, h in m["sha256"].items():
        assert hashlib.sha256((d / f).read_bytes()).hexdigest() == h, f
    j = pd.read_parquet(d / "jobs.parquet")
    assert len(j) == m["jobs"]
    cap = m["filters"]                  # the cluster's largest node (32 / 128,000 for the old one)
    assert (j["cpus"].between(1, cap["max_cpus"])).all()
    assert (j["mem_mb"].between(1, cap["max_mem_mb"])).all()
    assert (j["timelimit_min"] <= 10080).all()
    assert ((j["runtime_s"] >= 1) & (j["runtime_s"] <= j["timelimit_min"] * 60)).all()
    assert (j["job_id"] == np.arange(1001, 1001 + len(j))).all()
    assert j["submit_s"].is_monotonic_increasing
    span = WEEK                         # a replay window spans its lead-in, measured days and lead-out
    if m.get("kind") == "replay":
        span = int((m["leadin_hours"] + 24 * m["measured_days"] + m["leadout_hours"]) * 3600)
    assert j["submit_s"].between(0, span - 1).all()
    pairs = {tuple(l.split("\t")) for l in (d / "accounts.txt").read_text().splitlines()
             if l and not l.startswith("#")}
    assert set(zip(j["account"], j["user"])) == pairs
    lines = (d / "events.txt").read_text().splitlines()
    assert len(lines) == len(j)
    assert lines[0].startswith(f"-dt {j['submit_s'].iloc[0]} -e submit_batch_job | -J jobid_1001 ")
    size = j["class"].astype(str).str.split("-").str[0]
    assert (j["qos"] == size.map({"sm": "small", "med": "medium", "lg": "large"})).all()
    assert all(l.endswith(f"-q {q} pseudo.job") for l, q in zip(lines, j["qos"]))


@needs_build
@pytest.mark.parametrize("d", scenario_dirs("K") + scenario_dirs("N"), ids=lambda d: d.name)
def test_natural_weeks_hit_target(d):
    m = json.loads((d / "manifest.json").read_text())
    assert abs(m["achieved"]["rho"] / m["target_rho"] - 1) <= 0.02


@needs_build
@pytest.mark.parametrize("d", scenario_dirs("X"), ids=lambda d: d.name)
def test_shifting_segments_match_intent(d):
    m = json.loads((d / "manifest.json").read_text())
    j = pd.read_parquet(d / "jobs.parquet")
    j["seg"] = j["segment"].str.split(":").str[0].astype(int)
    j["day"] = j["submit_s"] // 86400
    assert (j["seg"] == j["day"]).all()
    target = m["target_rho"]
    for s in m["segments"]:
        day = j[j["seg"] == s["segment"]]
        seg_rho = max(s["rho_cpu"], s["rho_mem"])
        if s["name"] != "alternating bursts":   # blocks are at target, the day is not
            assert abs(seg_rho / target - 1) <= 0.10, s
        classes = set(day["class"].astype(str))
        if s["name"] == "small-short flood":
            assert classes == {"sm-short"}
        elif s["name"] == "large-long heavy":
            assert classes == {"lg-long"}
        elif s["name"] == "memory-heavy medium":
            assert classes <= {"med-short", "med-med", "med-long"}
            assert (day["mem_mb"] * 32 > day["cpus"] * 128000).all()
        elif s["name"] == "one-account burst":
            mem = day["mem_mb"] * day["runtime_s"]
            share = mem[day["account"] == m["burst_account"]].sum() / mem.sum()
            assert 0.4 <= share <= 0.6
        elif s["name"] == "alternating bursts":
            block = (day["submit_s"] % 86400) // (6 * 3600)
            for b, cls in day.groupby(block)["class"]:
                assert set(cls.astype(str)) == ({"sm-short"} if b % 2 == 0 else {"lg-long"})


@needs_build
@pytest.mark.parametrize("d", scenario_dirs("Y"), ids=lambda d: d.name)
def test_overlay_bursts_match_intent(d):
    m = json.loads((d / "manifest.json").read_text())
    j = pd.read_parquet(d / "jobs.parquet")
    base = j[j["segment"] == "base"]
    assert set(base["submit_s"] // 86400) == set(range(7))          # background every day
    assert abs(m["achieved"]["rho"] / m["target_rho"] - 1) <= 0.10
    assert m["hours_with_2plus_bursts"] > 0                         # bursts do overlap
    for b in m["bursts"]:
        jobs = j[j["segment"] == f"burst{b['burst']:02d}:{b['name']}"]
        assert len(jobs) == b["jobs"] >= 1
        lo, hi = b["start_h"] * 3600, (b["start_h"] + b["hours"]) * 3600
        assert jobs["submit_s"].between(lo, hi - 1).all(), b
        classes = set(jobs["class"].astype(str))
        if b["name"] == "small-short flood":
            assert classes == {"sm-short"}
        elif b["name"] == "large-long heavy":
            assert classes == {"lg-long"}
        elif b["name"] == "memory-heavy medium":
            assert classes <= {"med-short", "med-med", "med-long"}
            assert (jobs["mem_mb"] * 32 > jobs["cpus"] * 128000).all()
        elif b["name"] == "one-account burst":
            assert set(jobs["account"]) == {m["burst_account"]}


# --------------------------------------------------------------------------- setup workloads D (Phase 4)

DAY = 86400
LEAD = 12 * 3600
MEAS = (LEAD, LEAD + 2 * DAY)           # two measured days
TAIL = (MEAS[1], MEAS[1] + DAY)         # 24 h lead-out


def day_pool(n=60000, seed=0):
    """Synthetic trace jobs over weeks 0-15 with a time of day, account and source id."""
    df = synthetic(n, seed)
    rng = np.random.default_rng(seed + 1)
    df["week"] = rng.integers(0, 16, n)
    df["tod"] = rng.integers(0, DAY, n)
    df["submit"] = build.trace.WEEK0 + df["week"] * WEEK + rng.integers(0, 7, n) * DAY + df["tod"]
    acc = rng.choice([f"a{i}" for i in range(8)], n, p=[.3] + [.1] * 7)
    df["account"] = pd.Categorical(acc)
    df["user"] = pd.Categorical(["u" + a for a in acc])
    df["src_jobid"] = np.arange(n)
    df["src_state"] = "COMPLETED"
    return df


POOL = day_pool()


def day_cfg(**over):
    import yaml
    cfg = yaml.safe_load(build.CONFIG.read_text())["day"]["D"]
    return {**cfg, "pool_weeks": [1, 2, 3], **over}


def make_day(pattern, seed=1, **over):
    return build.day_workload(POOL, "D", pattern, day_cfg(**over), seed, 0.95)


def measured(kept):
    return kept[~kept["segment"].isin(["warmstart", "leadin", "leadout"])]


def test_day_windows_keep_time_of_day_and_pool_weeks():
    kept, info = make_day("nat")
    li, lo, m = kept[kept["segment"] == "leadin"], kept[kept["segment"] == "leadout"], measured(kept)
    assert len(li) and len(lo) and (m["segment"] == "nat").all()
    assert li["submit_s"].between(0, LEAD - 1).all()
    assert (li["submit_s"] == li["tod"] - (DAY - LEAD)).all()        # last 12 h of a day
    assert m["submit_s"].between(MEAS[0], MEAS[1] - 1).all()
    assert ((m["submit_s"] - LEAD) % DAY == m["tod"]).all()           # days start at midnight
    assert set((m["submit_s"] - LEAD) // DAY) == {0, 1}
    assert lo["submit_s"].between(TAIL[0], TAIL[1] - 1).all()
    assert (lo["submit_s"] - TAIL[0] == lo["tod"]).all()
    assert set(kept["week"]) <= {1, 2, 3}
    assert info["measured_window_s"] == list(MEAS) and len(info["measured_by_day"]) == 2
    for part in ("leadin", "measured", "leadout"):
        assert abs(max(info[part]["rho_cpu"], info[part]["rho_mem"]) / 0.95 - 1) <= 0.03, part


@pytest.mark.parametrize("pattern,classes", [("flood", {"sm-short"}), ("lglong", {"lg-long"})])
def test_day_class_patterns(pattern, classes):
    kept, _ = make_day(pattern)
    m = measured(kept)
    assert len(m) and set(m["class"].astype(str)) == classes


def test_day_memory_heavy_medium():
    m = measured(make_day("mem")[0])
    assert set(m["class"].astype(str)) <= {"med-short", "med-med", "med-long"}
    assert (m["mem_mb"] * 32 > m["cpus"] * 128000).all()


def test_day_one_account_burst():
    kept, info = make_day("acct")
    m = measured(kept)
    share = m.loc[m["account"] == info["burst_account"], "mem_s"].sum() / m["mem_s"].sum()
    assert info["burst_account"] == "a0" and 0.4 <= share <= 0.6


SIZE_CLASSES = {"small": {"sm-short", "sm-med", "sm-long"},
                "medium": {"med-short", "med-med", "med-long"},
                "large": {"lg-short", "lg-med", "lg-long"}}


def test_day_alternating_blocks_on_a_natural_base():
    kept, info = make_day("alt")
    base = kept[kept["segment"] == "base"]
    assert len(base) and base["submit_s"].between(MEAS[0], MEAS[1] - 1).all()
    assert [b["name"] for b in info["bursts"]] == ["small-short flood", "large"] * 4
    for b in info["bursts"]:                                        # 6-h blocks, in turn
        assert b["hours"] == 6 and b["start_h"] == 6 * b["burst"] and b["jobs"] >= 1
        jobs = kept[kept["segment"] == f"burst{b['burst']:02d}:{b['name']}"]
        t0 = LEAD + b["start_h"] * 3600
        assert jobs["submit_s"].between(t0, t0 + 6 * 3600 - 1).all()
        want = {"sm-short"} if b["name"] == "small-short flood" else {"lg-short", "lg-med", "lg-long"}
        assert set(jobs["class"].astype(str)) <= want
    # the base runs at 60% of target and the blocks add 40%: about target over the 48 h
    rho = max(info["measured"]["rho_cpu"], info["measured"]["rho_mem"])
    assert 0.8 <= rho / 0.95 <= 1.2


def test_day_overlapping_bursts_stay_in_the_measured_days():
    kept, info = make_day("over")
    assert len(info["bursts"]) == 24
    names = [b["name"] for b in info["bursts"]]
    assert {n: names.count(n) for n in set(names)} == {"small": 8, "medium": 8, "large": 8}
    base = kept[kept["segment"] == "base"]
    assert len(base) and base["submit_s"].between(MEAS[0], MEAS[1] - 1).all()
    for b in info["bursts"]:
        jobs = kept[kept["segment"] == f"burst{b['burst']:02d}:{b['name']}"]
        assert len(jobs) == b["jobs"] >= 1 and 1 <= b["hours"] <= 3
        assert b["start_h"] + b["hours"] <= 48
        assert set(jobs["class"].astype(str)) <= SIZE_CLASSES[b["name"]]
        t0 = LEAD + b["start_h"] * 3600
        assert jobs["submit_s"].between(t0, t0 + b["hours"] * 3600 - 1).all(), b


def test_day_leadin_and_leadout_shared_by_patterns_and_deterministic():
    a, _ = make_day("nat", seed=1)
    b, _ = make_day("flood", seed=1)
    c, _ = make_day("nat", seed=2)
    a2, _ = make_day("nat", seed=1)
    for part in ("warmstart", "leadin", "leadout"):
        ids = lambda k: sorted(k.loc[k["segment"] == part, "src_jobid"])
        assert ids(a) == ids(b) and ids(a) != ids(c), part
    assert a.equals(a2)


def test_warm_start_is_a_running_set_at_time_zero():
    kept, info = make_day("nat")
    w = kept[kept["segment"] == "warmstart"]
    assert len(w) and (w["submit_s"] == 0).all()
    src = POOL.set_index("src_jobid")
    full = src.loc[w["src_jobid"], "runtime_s"].to_numpy()
    assert (w["runtime_s"].to_numpy() >= 1).all() and (w["runtime_s"].to_numpy() <= full).all()
    assert (w["timelimit_s"].to_numpy() == src.loc[w["src_jobid"], "timelimit_s"].to_numpy()).all()
    # occupancy at target in the larger resource; one job is at most 1/16 of the cluster
    occ = max(w["cpus"].sum() / build.CAP_CPU, w["mem_mb"].sum() / build.CAP_MEM)
    assert abs(occ - 0.95) <= 1 / 32 and info["warmstart"]["jobs"] == len(w)
    # drawn in proportion to run time: long jobs are over-represented (length bias)
    pool = POOL[POOL["week"].isin([1, 2, 3])]
    assert full.mean() > 1.3 * pool["runtime_s"].mean()
    # each has used a uniform share of its run time: on average about half is left
    assert 0.4 < (w["runtime_s"].to_numpy() / full).mean() < 0.6


def test_day_one_day_without_leadin_or_leadout():
    kept, info = make_day("nat", leadin_hours=0, leadout_hours=0, measured_days=1,
                          warm_start=False)
    assert (kept["segment"] == "nat").all() and info["leadin"] is None and info["leadout"] is None
    assert info["warmstart"] is None
    assert kept["submit_s"].between(0, DAY - 1).all()


@needs_build
@pytest.mark.parametrize("d", scenario_dirs("D-"), ids=lambda d: d.name)
def test_day_workloads_match_intent(d):
    """Built D workloads (SPEC §9.4).

    Load bounds: one large-long job can carry up to 0.41 of a day's memory load, so 0.21 of
    the two measured days, and thinning keeps the prefix closest to target. A single-pattern
    window is then within about 0.11 of target. Lead-in and lead-out only need a loaded
    cluster (12 h and 24 h windows are coarser still).
    """
    m = json.loads((d / "manifest.json").read_text())
    j = pd.read_parquet(d / "jobs.parquet")
    lo, hi = m["measured_window_s"]
    assert set(m["pool_weeks"]) <= set(range(1, 13)) and hi - lo == m["measured_days"] * DAY
    li, out = j[j["segment"] == "leadin"], j[j["segment"] == "leadout"]
    warm = j[j["segment"] == "warmstart"]
    day = j[~j["segment"].isin(["warmstart", "leadin", "leadout"])]
    assert len(warm) == m["warmstart"]["jobs"] and (warm["submit_s"] == 0).all()
    occ = max(warm["cpus"].sum() / 512, warm["mem_mb"].sum() / 2_048_000)
    assert abs(occ - m["target_rho"]) <= 1 / 32
    assert li["submit_s"].between(0, lo - 1).all() and day["submit_s"].between(lo, hi - 1).all()
    assert out["submit_s"].between(hi, hi + m["leadout_hours"] * 3600 - 1).all()
    assert (len(li), len(day), len(out)) == (m["leadin"]["jobs"], m["measured"]["jobs"],
                                             m["leadout"]["jobs"])
    target, pat = m["target_rho"], m["pattern"]
    for part in ("leadin", "leadout"):
        assert max(m[part]["rho_cpu"], m[part]["rho_mem"]) / target >= 0.7, part
    rho = max(m["measured"]["rho_cpu"], m["measured"]["rho_mem"])
    if pat not in ("alt", "over"):                 # blocks or bursts are at target, the window is not
        assert abs(rho - target) <= 0.11, rho
    classes = set(day["class"].astype(str))
    if pat == "flood":
        assert classes == {"sm-short"}
    elif pat == "lglong":
        assert classes == {"lg-long"}
    elif pat == "mem":
        assert classes <= {"med-short", "med-med", "med-long"}
        assert (day["mem_mb"] * 32 > day["cpus"] * 128000).all()
    elif pat == "acct":
        mem = day["mem_mb"] * day["runtime_s"]
        assert 0.4 <= mem[day["account"] == m["burst_account"]].sum() / mem.sum() <= 0.6
    elif pat in ("alt", "over"):
        assert len(day[day["segment"] == "base"])
        assert len(m["bursts"]) == (4 * m["measured_days"] if pat == "alt" else 24)
        for b in m["bursts"]:
            jobs = day[day["segment"] == f"burst{b['burst']:02d}:{b['name']}"]
            t0 = lo + b["start_h"] * 3600
            assert len(jobs) == b["jobs"] >= 1
            assert jobs["submit_s"].between(t0, t0 + b["hours"] * 3600 - 1).all(), b
            want = ({"sm-short"} if b["name"] == "small-short flood"
                    else SIZE_CLASSES.get(b["name"], {"lg-short", "lg-med", "lg-long"}))
            assert set(jobs["class"].astype(str)) <= want, b


# --------------------------------------------------------------------------- test workloads T (Phase 5)

T_MEAS = (LEAD, LEAD + 5 * DAY)         # five measured days
T_WEEKS = {13, 14, 15, 16, 17, 18, 19, 21, 22, 23}


def t_cfg(**over):
    import yaml
    cfg = yaml.safe_load(build.CONFIG.read_text())["day"]["T"]
    return {**cfg, "pool_weeks": [13, 14, 15], **over}


def make_t(kind, seed=1, **over):
    return build.day_workload(POOL, "T", kind, t_cfg(**over), seed, 0.95)


def test_t_config_uses_test_weeks_only():
    import yaml
    cfg = yaml.safe_load(build.CONFIG.read_text())["day"]
    t, d = cfg["T"], cfg["D"]
    assert set(t["pool_weeks"]) == T_WEEKS and not set(t["pool_weeks"]) & set(d["pool_weeks"])
    assert t["measured_days"] == 5 and t["leadin_hours"] == 12 and t["leadout_hours"] == 24
    assert set(t["patterns"]) == {"nat", "shift", "over"}
    assert t["patterns"]["shift"]["days"] == ["nat", "acct", "alt", "over", "nat"]


def test_t_nat_spans_five_days_from_test_weeks():
    kept, info = make_t("nat")
    m = measured(kept)
    assert (m["segment"] == "nat").all() and set(kept["week"]) <= {13, 14, 15}
    assert m["submit_s"].between(*T_MEAS[:1], T_MEAS[1] - 1).all()
    assert set((m["submit_s"] - LEAD) // DAY) == set(range(5))
    assert info["measured_window_s"] == list(T_MEAS) and len(info["measured_by_day"]) == 5
    assert abs(max(info["measured"]["rho_cpu"], info["measured"]["rho_mem"]) / 0.95 - 1) <= 0.03


def test_t_shift_one_pattern_per_day():
    kept, info = make_t("shift")
    m = measured(kept)
    day = (m["submit_s"] - LEAD) // DAY
    assert m["submit_s"].between(T_MEAS[0], T_MEAS[1] - 1).all()
    keys = info["days"]
    assert keys == ["nat", "acct", "alt", "over", "nat"]
    assert [d["pattern"] for d in info["measured_by_day"]] == keys
    # every job's segment carries its own day and that day's pattern
    assert (m["segment"].str.split(":").str[0] == "day" + day.astype(str)).all()
    assert (m["segment"].str.split(":").str[1] == day.map(dict(enumerate(keys)))).all()
    for d in (0, 4):                                        # natural days at target
        assert (m.loc[day == d, "segment"] == f"day{d}:nat").all()
        assert abs(max(info["measured_by_day"][d]["rho_cpu"],
                       info["measured_by_day"][d]["rho_mem"]) / 0.95 - 1) <= 0.1
    acct = m[day == 1]
    share = acct.loc[acct["account"] == info["burst_account"], "mem_s"].sum() / acct["mem_s"].sum()
    assert 0.35 <= share <= 0.65          # one day of the small synthetic pool; built: 0.4-0.6
    # bursts numbered across the days: four 6-h blocks on day 2, twelve bursts on day 3
    b = info["bursts"]
    assert [x["burst"] for x in b] == list(range(16))
    assert [x["day"] for x in b] == [2] * 4 + [3] * 12
    for x in b:
        jobs = kept[kept["segment"] == f"day{x['day']}:{x['pattern']}:burst{x['day_burst']:02d}:{x['name']}"]
        assert len(jobs) == x["jobs"] >= 1
        t0 = LEAD + x["start_h"] * 3600
        assert jobs["submit_s"].between(t0, t0 + x["hours"] * 3600 - 1).all(), x
        assert 24 * x["day"] <= x["start_h"] and x["start_h"] + x["hours"] <= 24 * (x["day"] + 1)
        if x["pattern"] == "alt":
            assert x["hours"] == 6 and x["start_h"] == 48 + 6 * x["day_burst"]
            want = {"sm-short"} if x["name"] == "small-short flood" else SIZE_CLASSES["large"]
        else:
            want = SIZE_CLASSES[x["name"]]
        assert set(jobs["class"].astype(str)) <= want
    for d, key in ((2, "alt"), (3, "over")):
        assert len(m[m["segment"] == f"day{d}:{key}:base"])


def test_t_over_bursts_over_five_days():
    kept, info = make_t("over")
    assert len(info["bursts"]) == 60
    names = [b["name"] for b in info["bursts"]]
    assert {n: names.count(n) for n in set(names)} == {"small": 20, "medium": 20, "large": 20}
    base = kept[kept["segment"] == "base"]
    assert set((base["submit_s"] - LEAD) // DAY) == set(range(5))
    for b in info["bursts"]:
        assert b["start_h"] + b["hours"] <= 120 and 1 <= b["hours"] <= 3


def test_t_kinds_share_the_seed_frame_and_rebuild_identically():
    a, _ = make_t("nat", seed=1)
    b, _ = make_t("shift", seed=1)
    c, _ = make_t("nat", seed=2)
    d, _ = make_day("nat", seed=1, pool_weeks=[13, 14, 15])     # D's frame, same pool
    for part in ("warmstart", "leadin", "leadout"):
        ids = lambda k: sorted(k.loc[k["segment"] == part, "src_jobid"])
        assert ids(a) == ids(b) and ids(a) != ids(c), part
        assert ids(a) != ids(d), part                           # T's own streams, not D's
    assert a.equals(make_t("nat", seed=1)[0]) and b.equals(make_t("shift", seed=1)[0])


def test_t_shift_needs_one_pattern_per_day():
    with pytest.raises(ValueError):
        make_t("shift", measured_days=4)


@needs_build
@pytest.mark.parametrize("d", scenario_dirs("T-"), ids=lambda d: d.name)
def test_t_workloads_match_intent(d):
    """Built T workloads (SPEC §10.2). A five-day single-pattern window is thinned as one, so
    one large-long job (up to 0.41 of a day's memory) moves it by under 0.1 of target; a
    T-shift day is thinned on its own day, as an X segment was."""
    m = json.loads((d / "manifest.json").read_text())
    j = pd.read_parquet(d / "jobs.parquet")
    lo, hi = m["measured_window_s"]
    assert set(m["pool_weeks"]) == T_WEEKS and (lo, hi) == T_MEAS
    warm, li = j[j["segment"] == "warmstart"], j[j["segment"] == "leadin"]
    out = j[j["segment"] == "leadout"]
    day = j[~j["segment"].isin(["warmstart", "leadin", "leadout"])]
    assert abs(max(warm["cpus"].sum() / 512, warm["mem_mb"].sum() / 2_048_000)
               - m["target_rho"]) <= 1 / 32
    assert li["submit_s"].between(0, lo - 1).all() and day["submit_s"].between(lo, hi - 1).all()
    assert out["submit_s"].between(hi, hi + 24 * 3600 - 1).all()
    target, kind = m["target_rho"], m["pattern"]
    rho = max(m["measured"]["rho_cpu"], m["measured"]["rho_mem"])
    if kind == "nat":
        assert abs(rho / target - 1) <= 0.1, rho
    elif kind == "over":
        assert len(m["bursts"]) == 60 and len(day[day["segment"] == "base"])
    else:
        dn = (day["submit_s"] - lo) // DAY
        assert (day["segment"].str.split(":").str[1] == dn.map(dict(enumerate(m["days"])))).all()
        assert len(m["bursts"]) == 16
        # the account supplies half the day's load, each measured in its binding resource
        # (thin() targets max(CPU, memory) load; this account's jobs can be CPU-bound)
        acct = day[dn == m["days"].index("acct")]
        rho = lambda k: max((k["cpus"] * k["runtime_s"]).sum() / 512,
                            (k["mem_mb"] * k["runtime_s"]).sum() / 2_048_000)
        assert 0.4 <= rho(acct[acct["account"] == m["burst_account"]]) / rho(acct) <= 0.6
    for b in m.get("bursts", []):
        pre = f"day{b['day']}:{b['pattern']}:" if kind == "shift" else ""
        k = b["day_burst"] if kind == "shift" else b["burst"]
        jobs = day[day["segment"] == f"{pre}burst{k:02d}:{b['name']}"]
        t0 = lo + b["start_h"] * 3600
        assert len(jobs) == b["jobs"] >= 1
        assert jobs["submit_s"].between(t0, t0 + b["hours"] * 3600 - 1).all(), b
