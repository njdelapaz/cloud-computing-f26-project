"""Tests for the Step 6 metrics and pass rules (SPEC §8.5-8.6), on synthetic tables."""
import math

import pandas as pd
import pytest
import yaml

from evaluation.compare import compare
from evaluation.metrics import EVAL, bounded_slowdown, fairness, jain, segments, service

CFG = yaml.safe_load(EVAL.read_text())


def jobs(rows):
    j = pd.DataFrame(rows, columns=["wait_s", "run_s", "qos", "class", "account", "segment", "Submit"])
    j["day"] = ((j["Submit"] - j["Submit"].min()) // 86400).astype(int)
    return j


def test_jain_index():
    assert jain(pd.Series([2.0, 2.0, 2.0])) == pytest.approx(1.0)
    assert jain(pd.Series([1.0, 0.0, 0.0, 0.0])) == pytest.approx(0.25)


def test_bounded_slowdown_floors_short_runs():
    j = jobs([(600, 60, "small", "sm-short", "a", "", 0), (3600, 3600, "large", "lg-med", "b", "", 0)])
    assert list(bounded_slowdown(j, 600)) == pytest.approx([(600 + 60) / 600, 2.0])


def test_service_by_size_and_class():
    j = jobs([(60, 600, "small", "sm-short", "a", "", 0), (180, 600, "small", "sm-med", "a", "", 0),
              (600, 600, "large", "lg-long", "b", "", 0)])
    s = service(j, 600)
    assert s["jobs"] == 3 and s["wait_mean_min"] == pytest.approx(280 / 60)
    assert s["wait_mean_min_small"] == pytest.approx(2.0) and s["wait_mean_min_large"] == 10.0
    assert math.isnan(s["wait_mean_min_medium"]) and s["wait_mean_min_sm-med"] == 3.0


def test_fairness_skips_small_accounts():
    rows = [(0, 600, "small", "sm-short", "a", "", 0)] * 20 + \
           [(600, 600, "small", "sm-short", "b", "", 0)] * 20 + \
           [(99999, 600, "small", "sm-short", "c", "", 0)] * 3          # under 20 jobs: left out
    f = fairness(jobs(rows), 600, 20)
    assert f["jain_accounts"] == 2 and f["jain_bsld"] == pytest.approx(9 / 10)   # x = 1 and 2


def test_segments_days_and_bursts():
    j = jobs([(60, 1, "small", "sm-short", "a", "base", 0),
              (180, 1, "small", "sm-short", "a", "burst03:small-short flood", 86400 + 5)])
    s = segments(j)
    assert s["wait_mean_min_day0"] == 1.0 and s["wait_mean_min_day1"] == 3.0
    assert s["wait_mean_min_base"] == 1.0 and s["wait_mean_min_burst"] == 3.0


def metrics_table(adaptive_factor: float, large_factor: float = 1.0, noise: float = 0.02):
    """C0 is the best static; A1 = C0 * adaptive_factor on X and Y, equal on N."""
    rows = []
    static = {"B0": 3.0, "B1": 1.5, "C0": 1.0, "C1": 1.3, "C2": 1.2, "C3": 1.4}
    for wl in CFG["workloads"]:
        scen = wl.split("-")[0]
        for pol in CFG["policies"]:
            if pol in static:
                f = static[pol]
            else:
                f = 1.0 if scen == "N" else adaptive_factor
            base = 100.0 * f
            row = {"workload": wl, "scenario": scen, "seed": int(wl[-1]), "policy": pol,
                   "role": "matrix", "ok": True, "image_id": "img", "wait_mean_min": base,
                   "util": 0.75, "jain_bsld": 0.3}
            for q in ("small", "medium", "large"):
                row[f"wait_mean_min_{q}"] = base * (large_factor if (q == "large" and pol not in static) else 1)
            rows.append(row)
    for wl in CFG["repeats"]["workloads"]:                  # two more runs of each repeat policy
        for pol in CFG["repeats"]["policies"]:
            m = next(r for r in rows if r["workload"] == wl and r["policy"] == pol)
            for role, k in (("pilot", 1 + noise), ("repeat", 1 - noise)):
                rows.append({**m, "role": role, "wait_mean_min": m["wait_mean_min"] * k})
    return pd.DataFrame(rows)


def test_compare_yes_when_adaptive_beats_bar_beyond_noise():
    res = compare(metrics_table(0.8), CFG)
    assert res["bar"]["S*"] == "C0"
    assert res["noise_bands"]["X"]["band"] == pytest.approx(0.04, rel=0.05)
    assert res["verdict"]["A1"]["X"]["effective"] and res["verdict"]["A1"]["N"]["not_worse"]
    assert res["answer"] == "yes"


def test_compare_no_when_effect_inside_noise():
    res = compare(metrics_table(0.97, noise=0.05), CFG)          # 3% better, band ~10%
    assert not res["verdict"]["A1"]["X"]["effective"] and res["answer"] == "no"


def test_compare_guard_blocks_starving_large_jobs():
    res = compare(metrics_table(0.8, large_factor=2.0), CFG)      # large waits 1.6x S*'s
    pair = next(p for p in res["pairs"] if p["workload"] == "X-s1" and p["policy"] == "A1")
    assert pair["better_beyond_noise"] and not pair["guards"]["class_large"]
    assert res["answer"] == "no"


def test_compare_missing_run_is_not_effective():
    df = metrics_table(0.8)
    df = df[~((df["workload"] == "Y-s2") & (df["role"] == "matrix"))]
    res = compare(df, CFG)
    assert not res["verdict"]["A1"]["Y"]["complete"] and res["answer"] == "partly"


def test_exposure_splits_each_wait_over_the_states():
    import numpy as np
    from evaluation.favored import exposure
    log = [{"t_sim": 100, "state_before": "mix", "state": "small"},
           {"t_sim": 200, "state_before": "small", "state": "large"}]
    ex = exposure(log, np.array([50.0, 150.0, 250.0]), np.array([150.0, 250.0, 250.0]))
    assert ex.loc[0, "mix"] == pytest.approx(0.5) and ex.loc[0, "small"] == pytest.approx(0.5)
    assert ex.loc[1, "small"] == pytest.approx(0.5) and ex.loc[1, "large"] == pytest.approx(0.5)
    assert ex.loc[2, "large"] == 1.0 and ex.loc[2, "small"] == 0.0     # no wait: state at submit


# --------------------------------------------------------------------------- Phase 4 stage choice

SETUP = yaml.safe_load((EVAL.parent / "evaluation_setup.yaml").read_text())


def setup_table(factors: dict, noise: float = 0.05, large_factor: dict | None = None):
    """Matrix runs of every stage-1 policy on all 21 workloads: mean wait = 100 * factor."""
    rows = []
    for wl in SETUP["workloads"]:
        for pol in SETUP["stages"][1]["policies"]:
            f = factors.get(pol, 1.0)
            row = {"workload": wl, "policy": pol, "role": "matrix", "ok": True,
                   "wait_mean_min": 100.0 * f, "util": 0.8, "jain_bsld": 0.4,
                   "m_spells_medium": 3, "m_spells_large": 1, "m_active_share": 0.1}
            for q in ("small", "medium", "large"):
                lf = (large_factor or {}).get(pol, 1.0) if q == "large" else 1.0
                row[f"wait_mean_min_{q}"] = 100.0 * f * lf
            rows.append(row)
    for wl in SETUP["repeats"]["workloads"]:                 # two more runs, +-noise
        for pol in SETUP["repeats"]["policies"]:
            m = next(r for r in rows if r["workload"] == wl and r["policy"] == pol)
            for role, k in (("repeat", 1 + noise), ("repeat2", 1 - noise)):
                rows.append({**m, "role": role, "wait_mean_min": m["wait_mean_min"] * k})
    return pd.DataFrame(rows)


def test_select_picks_the_lowest_score():
    from evaluation.select import score_stage
    r = score_stage(setup_table({"A4-tight-60": 0.7, "A4-middle-60": 0.9, "A4-loose-60": 1.0},
                                noise=0.02), SETUP, 1)
    assert r["mean_band"] == pytest.approx(0.04, rel=0.01)
    assert r["choice"] == "A4-tight-60" and r["ties_with_lowest"] == ["A4-tight-60"]
    assert r["settings"]["A4-tight-60"]["score"] == pytest.approx(0.7)
    nat = r["settings"]["A4-tight-60"]["by_pattern"]["D-nat"]
    assert nat["seeds_beating_beyond_noise"] == 3 and not nat["flag_never_fires"]


def test_select_ties_go_to_fewer_guard_failures_then_the_looser_level():
    from evaluation.select import score_stage
    # all within a 10% band of each other: a tie; tight starves large jobs (guard fails)
    t = setup_table({"A4-tight-60": 0.90, "A4-middle-60": 0.92, "A4-loose-60": 0.95},
                    noise=0.05, large_factor={"A4-tight-60": 2.0})
    r = score_stage(t, SETUP, 1)
    assert set(r["ties_with_lowest"]) == {"A4-tight-60", "A4-middle-60", "A4-loose-60"}
    assert r["choice"] == "A4-loose-60"                 # middle and loose: 0 failures; looser
    assert r["settings"]["A4-tight-60"]["guard_failures"] == 12     # one per workload


def test_select_records_an_override_of_the_rule():
    import copy
    from evaluation.select import score_stage
    t = setup_table({"A4-tight-60": 0.90, "A4-middle-60": 0.92, "A4-loose-60": 0.95},
                    noise=0.05, large_factor={"A4-tight-60": 2.0})
    cfg = copy.deepcopy(SETUP)
    cfg["stages"][1].pop("chosen", None)
    r = score_stage(t, cfg, 1)
    assert r["chosen"] == r["choice"] == "A4-loose-60" and not r["overridden"]
    assert r["override_reason"] is None
    cfg["stages"][1].update(chosen="A4-tight-60", chosen_reason="requested")
    r = score_stage(t, cfg, 1)
    assert r["choice"] == "A4-loose-60" and r["chosen"] == "A4-tight-60" and r["overridden"]
    assert r["override_reason"] == "requested"
    cfg["stages"][1]["chosen"] = "A4-middle-30"
    with pytest.raises(ValueError):
        score_stage(t, cfg, 1)


def test_setup_stage1_choice_is_tight():
    assert SETUP["stages"][1]["chosen"] == "A4-tight-60"     # L*, task 4.5 (requested)


def test_setup_stage2_choice_is_120_min():
    st = SETUP["stages"][2]
    assert st["chosen"] == "A4-tight-120" and st["chosen"] in st["adaptive"]   # task 4.6
    assert SETUP["policies"][st["chosen"]]["overrides"] == {"target_level": "tight",
                                                            "stable_s": 7200}


def test_select_needs_every_workload():
    from evaluation.select import score_stage
    t = setup_table({"A4-tight-60": 0.5})
    t = t[~((t["workload"] == "D-alt-s2") & (t["policy"] == "A4-tight-60"))]
    r = score_stage(t, SETUP, 1)
    assert not r["settings"]["A4-tight-60"]["complete"] and r["choice"] != "A4-tight-60"


# --------------------------------------------------------------------------- Phase 4 favored

def a4_log():
    """Ticks every 100 s: armed, medium spell (2 ticks), stabilizing (2), armed, large (1)."""
    rows = [("base", "armed", False), ("medium", "active", True), ("medium", "active", False),
            ("base", "stabilizing", True), ("base", "stabilizing", False), ("base", "armed", False),
            ("large", "active", True), ("base", "stabilizing", True)]
    return [{"t_sim": 100 * (k + 1), "state": st, "phase": ph, "switch": sw,
             "phase_before": "armed", "median_wait_s": {"medium": 7200 + k, "large": 21600 + k}}
            for k, (st, ph, sw) in enumerate(rows)]


def test_phase_labels_and_exposure_over_phases():
    import numpy as np
    from evaluation.favored import PHASES, exposure, phase_labels
    log = a4_log()
    assert phase_labels(log) == ["armed", "active-medium", "active-medium", "stabilizing",
                                 "stabilizing", "armed", "active-large", "stabilizing"]
    ex = exposure(log, np.array([150.0, 50.0]), np.array([350.0, 50.0]), PHASES,
                  phase_labels(log), "armed")
    # job 0 waits 150-350: armed until the 200 s tick, then the medium spell (200-400)
    assert ex.loc[0, "armed"] == pytest.approx(0.25)
    assert ex.loc[0, "active-medium"] == pytest.approx(0.75)
    assert ex.loc[1, "armed"] == 1.0                     # no wait, submitted before tick 1


def test_waiting_at_start_and_group_stats():
    import numpy as np
    import pandas as pd
    from evaluation.favored import group_stats, waiting_at_start
    spells = [{"state": "medium", "t_start": 200}, {"state": "large", "t_start": 700}]
    sub, st = np.array([100.0, 200.0, 150.0, 600.0]), np.array([300.0, 400.0, 199.0, 800.0])
    assert waiting_at_start(spells, "medium", sub, st).tolist() == [True, False, False, False]
    assert waiting_at_start(spells, "large", sub, st).tolist() == [False, False, False, True]
    g = pd.DataFrame({"wait_s": [3600.0, 7200.0, 0.0], "b1_wait_s": [7200.0, 3600.0, 0.0]})
    r = group_stats(g)
    assert r["jobs"] == 3 and r["better"] == 1 and r["worse"] == 1
    assert r["saved_h"] == pytest.approx(1.0) and r["lost_h"] == pytest.approx(1.0)
    assert r["wait_h"] == pytest.approx(1.0) and r["b1_wait_h"] == pytest.approx(1.0)


def test_a4_groups_split_targeted_and_others():
    import pandas as pd
    from controller.summarize import a4_spells
    from evaluation.favored import a4_groups
    log = a4_log()
    spells = a4_spells(log, log[-1]["t_sim"], 2)["spells"]
    j = pd.DataFrame({"Submit": [150.0, 150.0, 650.0, 450.0],
                      "Start": [290.0, 600.0, 760.0, 500.0],
                      "qos": ["medium", "small", "large", "small"],
                      "b1_wait_s": [500.0, 100.0, 50.0, 50.0]})
    j["wait_s"] = j["Start"] - j["Submit"]
    rows = {(r["phase"], r["grouping"], r["group"]): r for r in a4_groups(j, log, spells)}
    t = rows[("active-medium", "waiting_at_start", "targeted")]
    assert t["jobs"] == 1 and t["better"] == 1                  # waited 140 s against 500
    o = rows[("active-medium", "waiting_at_start", "others")]
    assert o["jobs"] == 1 and o["worse"] == 1                   # the small job, 450 s vs 100
    assert rows[("active-medium", "mostly_in_phase", "targeted")]["jobs"] == 1
    assert rows[("active-large", "waiting_at_start", "targeted")]["jobs"] == 1
    assert rows[("stabilizing", "mostly_in_phase", "all")]["jobs"] == 1    # 450-500
    assert rows[("active-large", "mostly_in_phase", "targeted")]["jobs"] == 1  # 60 of 110 s
    assert rows[("armed", "mostly_in_phase", "all")]["jobs"] == 0


def test_a4_run_spells_counts_the_window_only():
    from controller.summarize import a4_spells
    from evaluation.favored import a4_run_spells
    log = a4_log()
    spells = a4_spells(log, log[-1]["t_sim"], 2)["spells"]
    r = a4_run_spells(log, spells, 100, 600, {"medium": 7200, "large": 21600})
    assert r["spells_medium"] == 1 and r["spells_large"] == 0       # large starts at 700
    assert r["time_share_active-medium"] == pytest.approx(0.4)      # 200-400 of 100-600
    assert r["time_share_stabilizing"] == pytest.approx(0.4)
    assert r["wait_at_trigger_min_medium"] == [round(7201 / 60, 1)]
    assert r["return_below_target_medium"] == 0


def test_summarize_a4_weights_by_jobs():
    import pandas as pd
    from evaluation.favored import summarize_a4
    df = pd.DataFrame([{"policy": "P", "phase": "armed", "grouping": "mostly_in_phase",
                        "group": "all", "jobs": n, "wait_h": w, "b1_wait_h": b, "saved_h": 0.0,
                        "lost_h": 0.0, "better": 0, "worse": 0}
                       for n, w, b in ((1, 4.0, 2.0), (3, 0.0, 2.0))])
    s = summarize_a4(df, ["policy"]).iloc[0]
    assert s["jobs"] == 4 and s["wait_h"] == pytest.approx(1.0) and s["ratio"] == pytest.approx(0.5)


# --- Phase 5: the five-day tests against B1 (SPEC §10.6, task 5.6) ---

def phase5_cfg():
    from evaluation.verdict import CFG as TEST_CFG
    return yaml.safe_load(TEST_CFG.read_text())


def phase5_table(factor: dict, b1_wait: float = 100.0, noise: float = 0.02, calm: tuple = (),
               large_factor: float = 1.0) -> pd.DataFrame:
    """B1 waits b1_wait (calm workloads 20 min); A4M = B1 * factor[kind]. Seed-1 repeats of
    both policies at 1 +/- noise."""
    cfg = phase5_cfg()
    rows = []
    for wl in cfg["workloads"]:
        kind = wl.rsplit("-s", 1)[0]
        for pol in cfg["policies"]:
            b = 20.0 if wl in calm else b1_wait
            base = b if pol == "B1" else b * factor[kind]
            row = {"workload": wl, "scenario": kind, "seed": int(wl[-1]), "policy": pol,
                   "role": "matrix", "ok": True, "image_id": "img", "wait_mean_min": base,
                   "util": 0.8, "jain_bsld": 0.3}
            for q in ("small", "medium", "large"):
                row[f"wait_mean_min_{q}"] = base * (large_factor if q == "large" and pol != "B1" else 1)
            for d in range(5):
                row[f"wait_mean_min_day{d}"] = base
            rows.append(row)
    for wl in cfg["repeats"]["workloads"]:
        for pol in cfg["repeats"]["policies"]:
            m = next(r for r in rows if r["workload"] == wl and r["policy"] == pol)
            for role, k in (("repeat", 1 + noise), ("repeat2", 1 - noise)):
                rows.append({**m, "role": role, "wait_mean_min": m["wait_mean_min"] * k})
    return pd.DataFrame(rows)


def _verdict(df):
    from evaluation.verdict import compare as verdict_compare
    return verdict_compare(df, phase5_cfg())["policies"]["A4M-tight-120"]


def test_verdict_yes_when_effective_on_shift_and_over():
    r = _verdict(phase5_table({"T-nat": 1.0, "T-shift": 0.6, "T-over": 0.6}))
    assert r["verdict"]["T-shift"]["effective"] and r["verdict"]["T-over"]["effective"]
    assert r["verdict"]["T-nat"]["status"] == "within noise" and r["answer"] == "yes"


def test_verdict_partly_and_no():
    assert _verdict(phase5_table({"T-nat": 1.0, "T-shift": 0.6, "T-over": 1.0}))["answer"] == "partly"
    r = _verdict(phase5_table({"T-nat": 1.0, "T-shift": 0.97, "T-over": 0.97}, noise=0.05))
    assert r["verdict"]["T-shift"]["status"] == "within noise" and r["answer"] == "no"


def test_verdict_guard_blocks_starving_large_jobs():
    r = _verdict(phase5_table({"T-nat": 1.0, "T-shift": 0.6, "T-over": 0.6}, large_factor=2.5))
    assert not r["verdict"]["T-shift"]["effective"] and r["answer"] == "no"
    assert r["verdict"]["T-over"]["seeds_failing_guards"]


def test_verdict_calm_workloads_are_not_judged():
    r = _verdict(phase5_table({"T-nat": 1.0, "T-shift": 0.6, "T-over": 0.6},
                            calm=("T-nat-s1", "T-nat-s2")))
    nat = r["verdict"]["T-nat"]
    assert nat["judged_seeds"] == [3] and nat["status"] == "not judged" and nat["not_worse"] is None
    assert r["answer"] == "undetermined"
    p = next(x for x in r["pairs"] if x["workload"] == "T-nat-s1")
    assert not p["judged"]


def test_verdict_on_the_test_results():
    from evaluation.verdict import ROOT as VROOT
    cfg = phase5_cfg()
    path = VROOT / cfg["metrics_out"]
    if not path.exists():
        pytest.skip("results/phase5/metrics.csv not built")
    r = _verdict(pd.read_csv(path))
    assert r["answer"] == "no"
    assert r["verdict"]["T-nat"]["judged_seeds"] == [3]
    assert not r["verdict"]["T-shift"]["effective"] and not r["verdict"]["T-over"]["effective"]
    assert r["calm_by_seed1_mean"]["answer"] == "no"


def test_a4m_analysis_handles_medium_only():
    from controller.summarize import a4_spells
    from evaluation.favored import a4_groups, a4_run_spells, summarize_spells
    log = a4_log()
    spells = [s for s in a4_spells(log, log[-1]["t_sim"], 2)["spells"] if s["state"] == "medium"]
    j = pd.DataFrame({"Submit": [150.0, 150.0], "Start": [290.0, 600.0],
                      "qos": ["medium", "small"], "b1_wait_s": [500.0, 100.0]})
    j["wait_s"] = j["Start"] - j["Submit"]
    rows = a4_groups(j, log, spells, ["medium"])
    assert {r["phase"] for r in rows} == {"active-medium", "stabilizing", "armed"}
    r = a4_run_spells(log, spells, 100, 600, {"medium": 7200})
    assert "spells_large" not in r and r["spells_medium"] == 1
    s = summarize_spells(pd.DataFrame([{"policy": "P", **r}]))["P"]
    assert s["spells_medium"] == 1 and "spells_large" not in s


# --- Phase 6: starvation per size class and every class by account (SPEC §11.4, task 6.2) ---

from evaluation.metrics import account_summary, account_table, starvation, tail_mean  # noqa: E402
from evaluation.metrics import ROOT  # noqa: E402

SR_CFG = yaml.safe_load((EVAL.parent / "evaluation_sr_initial.yaml").read_text())
ST = SR_CFG["metrics"]["starvation"]
H = 3600


def test_tail_mean_takes_the_top_percent_with_a_floor_of_five():
    w = list(range(1, 101))                                   # 100 jobs: 1% is 1, the floor is 5
    assert tail_mean(w) == pytest.approx((100 + 99 + 98 + 97 + 96) / 5)
    w = list(range(1, 1001))                                  # 1,000 jobs: 1% is 10
    assert tail_mean(w) == pytest.approx(sum(range(991, 1001)) / 10)
    assert tail_mean([7, 1, 3]) == pytest.approx(11 / 3)      # fewer than 5: all of them
    assert tail_mean([5, 5, 5, 5, 5, 5, 1]) == pytest.approx(5.0)   # ties at the cut
    assert math.isnan(tail_mean([]))
    w = list(range(1, 102))                                   # 101 jobs: 1.01 rounds up to 2, floor 5
    assert tail_mean(w) == pytest.approx(sum(range(97, 102)) / 5)


def st_jobs(rows):
    """rows: (wait_h, run_h, qos, account)."""
    return pd.DataFrame([{"wait_s": w * H, "run_s": r * H, "qos": q, "account": a} for w, r, q, a in rows])


def test_starvation_per_class_and_marks():
    j = st_jobs([(0, 1, "small", "a")] * 95 + [(5, 1, "small", "a")] * 4 + [(9, 1, "small", "b")]
                + [(2, 1, "medium", "c"), (8, 1, "medium", "c")])
    s = starvation(j, ST)
    assert s["wait_tail_h_small"] == pytest.approx((9 + 5 * 4) / 5)
    assert s["wait_max_h_small"] == 9 and s["jobs_over_4h_small"] == 5 and s["jobs_over_8h_small"] == 1
    assert s["wait_tail_h_medium"] == pytest.approx(5.0) and s["jobs_over_8h_medium"] == 0   # over is strict
    assert math.isnan(s["wait_tail_h_large"]) and math.isnan(s["wait_p99_h_large"])
    assert s["jobs_over_4h_large"] == 0


def test_every_class_by_account():
    j = st_jobs([(5, 1, "small", "a")] * 6 + [(0, 1, "small", "a")] * 4      # a: 10 jobs, 6 over 4 h
                + [(0, 1, "small", "b")] * 5                                   # b: 5 jobs, none over
                + [(6, 1, "small", "c")] * 2                                   # c: 2 jobs, both over
                + [(1, 1, "large", "d")] * 3)                                  # large: no long waits
    acc = account_table(j, ST, 600).set_index(["qos", "account"])
    assert set(acc.index) == {("small", "a"), ("small", "b"), ("small", "c"), ("large", "d")}
    a = acc.loc[("small", "a")]
    assert a["jobs"] == 10 and a["jobs_over_4h"] == 6 and a["wait_max_h"] == 5
    assert a["jobs_share"] == pytest.approx(10 / 17) and a["over_share"] == pytest.approx(6 / 8)
    assert a["wait_mean_h"] == pytest.approx(3.0) and a["bsld_mean"] == pytest.approx((6 * 6 + 4 * 1) / 10)
    assert math.isnan(acc.loc[("large", "d"), "over_share"])
    summ = account_summary(account_table(j, ST, 600), ST)
    # c has 2 jobs, under the 5-job minimum, so Jain is over a (bsld 4) and b (bsld 1)
    assert summ["jain_accounts_n_small"] == 2
    assert summ["jain_accounts_bsld_small"] == pytest.approx((4 + 1) ** 2 / (2 * (16 + 1)))
    assert summ["top_account_over_share_small"] == pytest.approx(6 / 8)
    assert summ["jain_accounts_n_large"] == 0 and math.isnan(summ["jain_accounts_bsld_large"])
    assert math.isnan(summ["top_account_over_share_large"])
    assert summ["jain_accounts_n_medium"] == 0


def test_old_configs_get_no_starvation_columns():
    from evaluation.metrics import settings
    assert "starvation" not in settings()["metrics"]           # Phases 3-5 metrics unchanged


R0303 = ROOT / "results/replay/check-R-0303-s1"


@pytest.mark.skipif(not (R0303 / "out/slurm_acct.out").exists()
                    or not (ROOT / "workloads/traces/R-0303-s1/jobs.parquet").exists(),
                    reason="the B1 run of R-0303-s1 is not here")
def test_starvation_on_the_r0303_b1_run_matches_spec_11_3():
    from evaluation.metrics import measured_jobs, run_accounts, run_metrics
    run = R0303.relative_to(ROOT)
    jobs = measured_jobs(run, "R-0303-s1", SR_CFG["metrics"])
    r = run_metrics(run, "R-0303-s1", SR_CFG, jobs)
    assert r["jobs"] == 4672
    for q, tail, mx in [("small", 5.64, 7.68), ("medium", 6.59, 7.59), ("large", 20.16, 20.42)]:
        assert r[f"wait_tail_h_{q}"] == pytest.approx(tail, abs=0.01)
        assert r[f"wait_max_h_{q}"] == pytest.approx(mx, abs=0.01)
    assert (r["jobs_over_4h_small"], r["jobs_over_4h_medium"], r["jobs_over_4h_large"]) == (66, 29, 56)
    assert r["jain_accounts_n_small"] == 22 and r["jain_accounts_n_large"] == 2
    assert r["jain_accounts_bsld_small"] == pytest.approx(0.12, abs=0.005)
    assert r["jain_accounts_bsld_large"] == pytest.approx(0.72, abs=0.005)
    acc = run_accounts(run, "R-0303-s1", SR_CFG, jobs).set_index(["qos", "account"])
    assert acc.loc[("large", "account098"), "jobs_over_4h"] == 45
    assert acc.loc[("small", "account001"), "jobs_over_4h"] == 50


# --- Phase 6: the initial test's choice of the bar and SR-4 against it (SPEC §11.8, task 6.6) ---

from evaluation import starvation as sv  # noqa: E402

SV_CFG = {**SR_CFG, "workloads": ["R-x-s1", "R-x-s2"], "noise_workload": "R-x-s1"}


def sv_row(wl, pol, role="matrix", tails=(5.0, 5.0, 20.0), means=(10.0, 20.0, 60.0), util=0.7, jain=0.5):
    r = {"workload": wl, "policy": pol, "role": role, "ok": True, "util": util, "jain_bsld": jain,
         "wait_mean_min": 15.0}
    for q, t, mn in zip(sv.SIZES, tails, means):
        r[f"wait_tail_h_{q}"], r[f"wait_mean_min_{q}"] = t, mn
    return r


def sv_table(extra=()):
    rows = [sv_row("R-x-s1", "W2"), sv_row("R-x-s1", "W2", "repeat", tails=(6.0, 5.0, 21.0)),
            sv_row("R-x-s1", "W2", "repeat2", tails=(4.0, 5.0, 19.0)),
            sv_row("R-x-s1", "SR-4", tails=(5.0, 5.0, 20.0)), sv_row("R-x-s1", "SR-4", "repeat", tails=(5.5, 5.0, 20.0)),
            sv_row("R-x-s1", "SR-4", "repeat2", tails=(4.5, 5.0, 20.0)), sv_row("R-x-s2", "W2")]
    return pd.DataFrame(rows + list(extra))


def test_sv_noise_bands_take_the_larger_relative_range():
    b = sv.noise_bands(sv_table(), SV_CFG)
    assert b["small"]["band"] == pytest.approx((6 - 4) / 5)             # W2's 0.4 beats SR-4's 0.2
    assert b["medium"]["band"] == 0 and b["large"]["band"] == pytest.approx(2 / 20)
    assert b["mean_band"] == pytest.approx((0.4 + 0 + 0.1) / 3)


def test_sv_guard_has_a_ten_minute_floor():
    g = SV_CFG["guards"]
    ref = pd.Series(sv_row("w", "W2", means=(4.0, 20.0, 60.0)))
    ok = pd.Series(sv_row("w", "X", means=(12.0, 24.0, 60.0)))           # small 3x but only 8 min more
    bad = pd.Series(sv_row("w", "X", means=(4.0, 20.0, 80.0)))           # large 33% and 20 min more
    assert all(sv.guards(ok, ref, g).values())
    assert sv.guards(bad, ref, g) == {"wait_small": True, "wait_medium": True, "wait_large": False,
                                      "utilization": True, "jain": True}
    worse_util = pd.Series(sv_row("w", "X", util=0.68))
    assert not sv.guards(worse_util, ref, g)["utilization"]


def test_sv_choice_lowest_score_and_ties():
    extra = [sv_row("R-x-s1", "W1", tails=(4.0, 5.0, 20.0)), sv_row("R-x-s2", "W1", tails=(4.0, 5.0, 20.0)),
             sv_row("R-x-s1", "W3", tails=(2.0, 5.0, 20.0)), sv_row("R-x-s2", "W3", tails=(2.0, 5.0, 20.0))]
    df = sv_table(extra)
    s = sv.w_scores(df, SV_CFG)
    assert s["W2"]["score"] == pytest.approx(1.0) and s["W1"]["score"] < 1 and s["W3"]["score"] < s["W1"]["score"]
    c = sv.choose(s, 0.0, ["W1", "W2", "W3"])
    assert c["pick"] == "W3" and c["tied_with_it"] == ["W3"]
    c = sv.choose(s, 0.5, ["W1", "W2", "W3"])                            # all within 50%: the mildest wins
    assert c["tied_with_it"] == ["W1", "W2", "W3"] and c["pick"] == "W1"
    s["W1"]["guard_failures"] = 2                                         # ... unless it fails more guards
    assert sv.choose(s, 0.5, ["W1", "W2", "W3"])["pick"] == "W2"


def test_sv_outcome_better_worse_neither():
    bands = {"small": {"band": 0.2}, "medium": {"band": 0.2}, "large": {"band": 0.1}}
    bar = pd.Series(sv_row("w", "W2", tails=(5.0, 1.0, 20.0)))           # medium calm: not judged
    better = pd.Series(sv_row("w", "SR-4", tails=(3.0, 9.0, 20.5)))
    r = sv.outcome(better, bar, bands, SV_CFG)
    assert r["verdict"] == "better" and r["classes_better"] == ["small"] and r["tail_relative"]["medium"] is None
    worse = pd.Series(sv_row("w", "SR-4", tails=(3.0, 1.0, 25.0)))
    assert sv.outcome(worse, bar, bands, SV_CFG)["verdict"] == "worse"
    neither = pd.Series(sv_row("w", "SR-4", tails=(4.5, 1.0, 21.0)))
    assert sv.outcome(neither, bar, bands, SV_CFG)["verdict"] == "neither"
    guard = pd.Series(sv_row("w", "SR-4", tails=(3.0, 1.0, 20.0), means=(10.0, 20.0, 90.0)))
    r = sv.outcome(guard, bar, bands, SV_CFG)
    assert r["verdict"] == "worse" and r["guards_failed"] == ["wait_large"]


def test_tune_sr_scores_candidates_against_the_reference():
    from evaluation import tune_sr
    cfg = {**SV_CFG, "candidates": ["SR-L16", "SR-L8"], "reference": "W2"}
    extra = [sv_row("R-x-s1", "SR-L8", tails=(5.0, 5.0, 10.0)), sv_row("R-x-s2", "SR-L8", tails=(5.0, 5.0, 10.0)),
             sv_row("R-x-s1", "SR-L16", tails=(5.0, 5.0, 16.0)), sv_row("R-x-s2", "SR-L16", tails=(5.0, 5.0, 16.0))]
    res = tune_sr.tune(sv_table(extra), cfg, mean_band=0.0)
    assert res["choice"]["pick"] == "SR-L8"                                # lowest score
    assert res["class_gmean_ratio_to_reference"]["SR-L8"]["large"] == pytest.approx(0.5)
    res = tune_sr.tune(sv_table(extra), cfg, mean_band=0.5)
    assert res["choice"]["pick"] == "SR-L16"                               # tied: the longer threshold
    assert res["tail_h"]["W2"]["R-x-s1"]["large"] == 20.0


# --- Phase 6: analysis of the tests (SPEC §11.9, task 6.8) ---

from evaluation import sr_tests  # noqa: E402

ST_CFG = {**SV_CFG, "bar": "W2", "baseline": "B1", "tested": "SR-A", "also_tested": ["SR-B"], "record": []}


def st_table():
    """W2's seed-1 bands: small 0.2, medium 0, large 0.1. SR-A better than W2 on both seeds
    (small 3 h against 5 h); SR-B better on seed 1 and worse on seed 2 (large 30 h)."""
    rows = [sv_row("R-x-s1", "W2"), sv_row("R-x-s1", "W2", "repeat", tails=(5.5, 5.0, 21.0)),
            sv_row("R-x-s1", "W2", "repeat2", tails=(4.5, 5.0, 19.0)), sv_row("R-x-s2", "W2"),
            sv_row("R-x-s1", "B1", tails=(6.0, 5.0, 20.0)), sv_row("R-x-s2", "B1", tails=(6.0, 5.0, 20.0))]
    for p, s2 in (("SR-A", (3.0, 5.0, 20.0)), ("SR-B", (3.0, 5.0, 30.0))):
        rows += [sv_row("R-x-s1", p, role, tails=(3.0, 5.0, 20.0)) for role in ("matrix", "repeat", "repeat2")]
        rows.append(sv_row("R-x-s2", p, tails=s2))
    return pd.DataFrame(rows)


def test_sr_tests_answer_yes_partly_no():
    assert sr_tests.answer({"a": "better", "b": "better"}) == "yes"
    assert sr_tests.answer({"a": "better", "b": "worse"}) == "partly"
    assert sr_tests.answer({"a": "neither", "b": "worse"}) == "no"
    assert sr_tests.answer({}) == "no"


def test_sr_tests_answers_baseline_and_scores():
    res = sr_tests.analyse(st_table(), ST_CFG)
    a, b = res["answers"]["SR-A"], res["answers"]["SR-B"]
    assert a["answer"] == "yes" and a["verdicts"] == {"R-x-s1": "better", "R-x-s2": "better"}
    assert a["noise_bands"]["small"]["band"] == pytest.approx(0.2)            # W2's range: SR-A's is 0
    assert a["class_gmean_ratio"]["small"] == pytest.approx(0.6)
    assert b["answer"] == "partly" and b["verdicts"]["R-x-s2"] == "worse"
    base = res["against_baseline"]
    assert base["W2"]["reference"] == "B1"
    assert base["W2"]["verdicts"] == {"R-x-s1": "neither", "R-x-s2": "neither"}  # 5 h vs 6 h: inside the 20% band
    assert base["SR-A"]["verdicts"] == {"R-x-s1": "better", "R-x-s2": "better"}
    assert res["scores"]["W2"]["B1"]["score"] == pytest.approx(1.2 ** (1 / 3))  # small 1.2, the rest 1
    assert res["scores"]["B1"]["W2"]["guard_failures"] == 0
    assert res["extras"]["SR-A"]["R-x-s1"]["class"]["small"] == {"wait_tail_h": 3.0, "wait_mean_min": 10.0}
    assert res["runs"]["by_policy"] == {"B1": 2, "W2": 4, "SR-A": 4, "SR-B": 4}


def test_sr_tests_record_is_reported_not_answered_with_its_own_bands():
    df = pd.concat([st_table(), pd.DataFrame([sv_row("R-x-s1", "OLD", tails=(1.0, 5.0, 20.0)),
                                              sv_row("R-x-s2", "OLD", tails=(1.0, 5.0, 20.0))])])
    res = sr_tests.analyse(df, {**ST_CFG, "record": ["OLD"]})
    assert set(res["answers"]) == {"SR-A", "SR-B"}
    assert res["record_against_bar"]["OLD"]["answer"] == "yes"
    assert "OLD" in res["scores"]["W2"]


def test_sr_tests_variants_are_judged_beside_the_answer():
    res = sr_tests.analyse(st_table(), {**ST_CFG, "also_tested": [], "variants": ["SR-B"]})
    assert set(res["answers"]) == {"SR-A"} and res["variants"] == ["SR-B"]
    v = res["variants_against_bar"]["SR-B"]
    assert v["answer"] == "partly" and v["verdicts"] == {"R-x-s1": "better", "R-x-s2": "worse"}
    assert "SR-B" in res["against_baseline"] and "SR-B" in res["scores"]["W2"]
    assert sr_tests.shown({**ST_CFG, "variants": ["SR-C"]}) == ["B1", "W2", "SR-A", "SR-B", "SR-C"]


def test_sr_tests_accounts_side_by_side():
    cols = dict(role="matrix", workload="R-x-s1", qos="small", wait_mean_h=0.5, wait_max_h=5.0, jobs_over_8h=0)
    acc = pd.DataFrame([{**cols, "policy": p, "account": a, "jobs": n, "jobs_over_4h": o}
                        for p, a, n, o in [("B1", "a1", 10, 0), ("W2", "a1", 10, 0), ("SR-A", "a1", 10, 0),
                                           ("B1", "a2", 4, 1), ("W2", "a2", 4, 3)]])
    out = sr_tests.accounts_side_by_side(acc, ["B1", "W2", "SR-A"])["R-x-s1"]["small"]
    assert list(out) == ["a2", "a1"]                                           # more jobs over 4 h first
    assert out["a2"]["SR-A"] is None and out["a2"]["W2"]["jobs_over_4h"] == 3
    assert out["a1"]["B1"] == {"jobs": 10, "wait_mean_h": 0.5, "wait_max_h": 5.0, "jobs_over_4h": 0, "jobs_over_8h": 0}


def test_sr_tests_config_names_runs_that_exist():
    cfg = yaml.safe_load(sr_tests.CFG.read_text())
    assert sr_tests.tested(cfg) == ["SR-4L12", "SR-M4"] and cfg["record"] == ["SR-4"]
    assert sr_tests.variants(cfg) == ["W2-NS", "SR-4L12-NS", "SR-4L8-NS"]
    for p in [cfg["bar"], cfg["baseline"], *sr_tests.tested(cfg), *sr_tests.variants(cfg), *cfg["record"]]:
        assert p in cfg["policies"]
    assert {cfg["bar"], *sr_tests.tested(cfg), *sr_tests.variants(cfg)} <= set(cfg["repeats"]["policies"])
    assert sorted(cfg["figure_order"]) == sorted(sr_tests.shown(cfg))


def test_sr_tests_on_the_r0405_results():
    cfg = yaml.safe_load(sr_tests.CFG.read_text())
    res = sr_tests.analyse(pd.read_csv(ROOT / cfg["metrics_out"]), cfg)
    assert {t: r["answer"] for t, r in res["answers"].items()} == {"SR-4L12": "no", "SR-M4": "no"}
    for t in ("SR-4L12", "SR-M4"):
        assert set(res["answers"][t]["verdicts"].values()) == {"worse"}
        assert set(res["against_baseline"][t]["verdicts"].values()) == {"worse"}
        assert res["answers"][t]["class_gmean_ratio"]["large"] > 2
    assert res["against_baseline"]["W2"]["verdicts"] == {"R-0405-s1": "better", "R-0405-s2": "neither",
                                                         "R-0405-s3": "worse"}
    v = res["variants_against_bar"]
    assert v["W2-NS"]["verdicts"] == {"R-0405-s1": "neither", "R-0405-s2": "worse", "R-0405-s3": "better"}
    assert v["SR-4L12-NS"]["verdicts"] == {"R-0405-s1": "better", "R-0405-s2": "worse", "R-0405-s3": "worse"}
    assert v["SR-4L12-NS"]["per_workload"]["R-0405-s2"]["guards_failed"] == ["jain"]
    assert res["scores"]["W2"]["SR-4L12-NS"]["guard_failures"] == 1
    assert v["SR-4L8-NS"]["verdicts"] == {"R-0405-s1": "better", "R-0405-s2": "better", "R-0405-s3": "worse"}
    assert v["SR-4L8-NS"]["per_workload"]["R-0405-s3"]["classes_worse"] == ["large"]
    assert res["against_baseline"]["SR-4L8-NS"]["verdicts"] == v["SR-4L8-NS"]["verdicts"]
    assert res["scores"]["W2"]["SR-4L8-NS"]["guard_failures"] == 0
    assert res["scores"]["W2"]["SR-4L8-NS"]["score"] < res["scores"]["W2"]["SR-4L12-NS"]["score"]
    # the B1-baseline report (REPORT_R0405.md): every policy, the record SR-4 included, against B1
    ab = res["against_baseline"]
    assert set(ab) == {"W2", "W2-NS", "SR-4", "SR-4L12", "SR-M4", "SR-4L12-NS", "SR-4L8-NS"}
    assert set(ab["SR-4"]["verdicts"].values()) == {"worse"}
    assert ab["SR-4L8-NS"]["verdicts"] == {"R-0405-s1": "better", "R-0405-s2": "better", "R-0405-s3": "worse"}
    assert not any("better" in ab[p]["verdicts"].values() and set(ab[p]["verdicts"].values()) == {"better"}
                   for p in ab)                                      # no policy better on every seed
    b = sr_tests.baseline_bands(res)
    assert b["W2"] == b["SR-4L12"] and set(b) >= set(ab)
