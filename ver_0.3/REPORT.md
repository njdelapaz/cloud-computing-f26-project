# REPORT — Adaptive Slurm priority weights (ver_0.3)

This report covers the revised strategy: short priority boosts on top of a typical site
setting, B1. It has two parts:
- the setup on two-day workloads, which chose the setting (Phase 4);
- the five-day tests of that setting on months the setup never saw (Phase 5).

The workloads and experiments of the earlier design are left out. §1 describes the parts of
the system the revised strategy still uses. All paths are relative to `ver_0.3/`, and the
codes are explained in §9.

**Status, 2026-11-29.** Complete. The setup chose a setting, the tests judged it on new
months, and the answer for the revised strategy is **no** (§4.3, SPEC §10.6).

## Summary

> Can temporarily favoring medium or large jobs, triggered when that class's waiting jobs
> have waited past a target and always followed by a return to B1, shorten waits compared
> with B1 alone? Overall, by the regular metrics, and for the favored class while it is
> favored (SPEC §9.1).

**The strategy (A4).** B1 runs by default. When the waiting jobs of one size class have waited
past a target, that class gets a 5,000-point boost for 60 minutes. Then the policy returns to
B1 and holds it for a stabilization period before it can boost again.

**Setup (Phase 4): it chose A4-tight-120.** Tight targets (medium 2 h, large 6 h) and
120 minutes of stabilization, chosen on 12 two-day workloads from January to March.
- **Mean wait:** 0.85 of B1's over the 12 setup workloads (0.78 on the seeds with a real
  queue). This is within the noise band (0.36). It beat B1 beyond noise on 3 workloads and
  lost beyond noise on none.
- **Medium boosts help the jobs they target.** Medium jobs waiting when a medium spell began
  waited 0.70 of their B1 waits.
- **Large boosts do not.** Large jobs waiting when a large spell began waited 1.27 of their
  B1 waits, and large jobs overall 1.33.
- **A spell rarely clears the backlog.** Under a standing queue the policy cycles every
  190 minutes.

**Tests (Phase 5): the answer is no.** The medium-only variant, **A4M-tight-120**, was tested
against plain B1 on nine five-day workloads from April to June: 30 runs. It had to beat B1
beyond noise on every judged seed of `T-shift` and `T-over`, with the guards holding.
- **It beat B1 beyond noise on no workload,** and a guard failed on 7 of 9. Mean wait was
  lower on two `T-shift` seeds (×0.59 and ×0.83, inside that kind's 0.43 band) and higher
  everywhere else. `T-nat` was not judged: two of its seeds were calm.
- **Medium jobs gained more than in the setup, the others paid more.** Medium jobs waiting
  when a medium spell began waited ×0.48 of their B1 waits; the other jobs waiting then
  waited ×1.30, losing more job-hours than the medium jobs saved. Large jobs waited longer
  on 8 of 9 workloads, although A4M never boosts them, and small jobs on 6.
- **The setup's edge did not carry over.** It was inside the noise band on January to March
  (×0.85); on April to June the geometric mean is ×1.16 over all nine workloads and ×1.00
  over the seven judged ones.

## 1. The system

| Part | What | Where |
|---|---|---|
| Cluster | 16 nodes × 32 cores × 128 GB, one partition, Slurm's backfill scheduler, priority recomputed every minute, in the UB Slurm Simulator (Slurm 23.11 with the simulator patches) | SPEC §2, `sim/` |
| Trace | Six months of a real site's job records, filtered to single-node CPU jobs; 8 data checks pass. The setup draws on January to March, the tests on April to June | SPEC §3, `workloads/trace.py`, `results/profile/` |
| Job classes | 9 classes: size small / medium / large (up to 1/16 and 1/4 of a node) × time limit short / medium / long (up to 4 h and 24 h). Small jobs are 71–91% of the jobs in every workload | SPEC §4, `config/classes.yaml` |
| Workloads | Cut from the trace and thinned to 95% of the cluster's memory. `D`: two-day setup workloads. `T`: five-day test workloads. Both start warm, with a lead-in and a lead-out | SPEC §9.4, §10.2; `config/scenarios.yaml`; `workloads/build.py` |
| Baseline, B1 | The example on Slurm's multifactor priority page, as published: fair share 10,000, age 1,000, job size 1,000, partition 1,000, QOS 0; 14-day decay and maximum age. Fair share decides most of the order | SPEC §8.2, `config/priority/B1.*` |
| Boost states | B1M and B1L: B1 plus `PriorityWeightQOS = 5000`, with only the favored class's QOS raised, so its jobs get 5,000 extra points. That is about three typical fair-share gaps under B1 | SPEC §9.2, `config/weights.yaml`, rendered by `sim/weights.py` |
| Mechanism | A simulator patch adds a policy tick every 10 simulated minutes. Each tick writes a queue snapshot, runs the Python controller, and applies the chosen configuration in place. The simulator has no RPC thread, so an outside `scontrol` cannot do this | SPEC §7, `sim/patches/policy_hook.patch` |
| Policies | A4: boost spells on wait targets, with a return to B1 and a stabilization period. A4M: A4 with medium only | SPEC §9.3, §10.3; `controller/policy.py`, `config/triggers_A4.yaml` |
| Evaluation | Batches, checks and reruns; metrics; the choice of setting; the targeted-job analysis; figures | `sim/batch.py`, `evaluation/` |

**Checks.**
- **Boost states** (first 37 h of `D-nat-s1`, `results/phase4/states_check.json`): all 8
  scheduled switches applied in order, and priorities were recalculated 1.9 s after each.
  Favored jobs carried exactly 5,000 QOS points and all others 0. The favored job was ahead
  in 95.7% of 152,917 cross-class pairs, and in every pair whose B1 gap was under 5,000.
- **A4 and A4M** (first 36 h of `D-alt-s1` and of `T-shift-s1`): 1,073 and 1,117 ticks
  logged by both the simulator and the controller, every switch applied, and replay of the
  controller's decisions exact. A4M had only medium spells.
- **Every run** must pass `sim/check_run.py`: each job ran exactly once, with its own CPUs,
  memory, limit, user, account and QOS, and for its trace run time. Adaptive runs must also
  pass `controller/summarize.py`: every tick logged on both sides, every switch applied,
  replay exact. A run that fails is rerun once, then excluded and listed.

## 2. The strategy (A4)

| Part | Setting |
|---|---|
| Baseline | B1, which is also the bar every setting is compared with (S-A) |
| Boost states | B1M (medium) and B1L (large). There is no small state (S-C) |
| Trigger | Every 10 minutes, the median wait of each class's waiting jobs, `w_c`, is compared with its target (S-B). A class qualifies at or above its target, if it is at least 10% of the waiting jobs and at least 20 jobs wait (S-G). The same class on two ticks in a row starts a spell |
| Target levels | tight: medium 2 h, large 6 h; middle: 4 h / 12 h; loose: 8 h / 24 h |
| Cycle | `armed` → favor the class for 60 minutes → return to B1 → `stabilizing` for `T_stable` (the queue is not read) → `armed`. `T_stable` ∈ {0, 30, 60, 120, 240, 480} min (S-E) |

Each spell is short and fixed, and every one ends in B1 followed by a hold, so one boost's
backlog cannot set off the next straight away. The trigger reads only the waiting queue and
needs no calibration run. The design questions (S-A to S-G) and their answers are in SPEC
§9.9.

## 3. Setup (Phase 4)

### 3.1 Setup workloads (`D`)

| Item | Setting |
|---|---|
| Source | Trace weeks 1–12 (January to March), without the maintenance week. The tests use other months (S-F) |
| Frame | A warm start: at time 0, the running set of a busy cluster at 95% of memory (232–287 jobs). Then a 12 h natural lead-in, two measured days from Monday midnight, and a 24 h natural lead-out (S-D). Each run continues until every job has ended |
| Patterns | `nat` (natural), `acct` (one account supplies half the load), `alt` (6 h blocks alternating a small-job flood and large jobs on a 60% natural base), `over` (24 bursts of 1–3 h, one size class each, on a 60% base) |
| Size | 4 patterns × 3 seeds = 12 workloads, 6.9k–24.3k measured jobs |

Three more patterns were built and then dropped on request:
- a large-long heavy pattern (180 measured jobs, the noisiest);
- a small-job flood, which cannot trigger the policy;
- memory-heavy medium jobs, where a medium boost has nothing to move them ahead of.

### 3.2 How the setting was chosen

Two stages, each scored on all 12 workloads (SPEC §9.5–9.6):
- **Score:** each setting's mean wait divided by B1's on the same workload, averaged
  geometrically over the 12.
- **Noise band:** B1 and A4-middle-60 ran three times on seed 1 of each pattern. The band is
  the larger relative range of mean wait over the three runs. It was nat 0.69, acct 0.28,
  alt 0.23 and over 0.22, a mean of 0.36.
- **Guards,** per workload against B1: no size class's mean wait more than 25% higher,
  utilization at most 1 point lower, Jain's fairness index over accounts at most 0.05 lower.
- **Rule, fixed before the runs:**
  - the lowest score wins;
  - settings within the noise band of the lowest tie;
  - ties go to the fewest guard failures, then the looser level or longer period.

All 124 runs passed their checks at the first attempt: stage 1 had 48 runs plus 16 repeats,
stage 2 had 60.

### 3.3 Stage 1: target level, at `T_stable` = 60 min

| Level | Score | Beats B1 beyond noise | Spells per day, medium / large | Time favored | Guard failures (of 60) |
|---|---|---|---|---|---|
| tight | **0.87** | better on 2, worse on 0 | 2.2–5.8 / 1.0–1.8 | 17–30% | 18 |
| middle | 1.02 | better on 1, worse on 1 | 1.8–5.7 / 0–0.5 | 9–24% | 18 |
| loose | 1.07 | better on 0, worse on 1 | 0.5–3.8 / 0 | 2–15% | 13 |

All three tied within the band, and the rule picked loose on guard failures. **Tight was
chosen instead, on request.** It has the lowest score and the only wins beyond noise. Loose
fires about twice a day and never for large, so stage 2's periods would barely have differed.

### 3.4 Stage 2: `T_stable`, at the tight level

| `T_stable` | Score | Beats B1 beyond noise | Time favored | Small | Medium | Large | Guard failures (of 60) |
|---|---|---|---|---|---|---|---|
| 0 | 0.97 | better on 0, worse on 1 | 14–48% | ×1.25 | ×0.66 | ×1.39 | 16 |
| 30 | 0.87 | better on 1, worse on 0 | 19–39% | ×0.98 | ×0.69 | ×1.40 | 14 |
| 60 | 0.87 | better on 2, worse on 0 | 17–30% | ×1.00 | ×0.76 | ×1.48 | 18 |
| **120** | **0.85** | better on 3, worse on 0 | 13–21% | ×0.86 | ×0.75 | ×1.33 | 14 |
| 240 | 0.93 | better on 1, worse on 0 | 7–13% | ×0.97 | ×0.85 | ×1.24 | 13 |
| 480 | 1.00 | better on 2, worse on 2 | 6–8% | ×0.99 | ×1.08 | ×1.25 | 17 |

The class columns are geometric means of each class's mean-wait ratio to B1. All six tied, and
the rule picked 240 min by one guard failure (13 against 14). **120 min was chosen instead, on
request,** for the lowest score and the most wins beyond noise.
- **Short periods:** at 0, spells run back to back and small jobs wait a quarter longer.
- **Long periods:** at 480, the boost is too rare to help medium jobs.

![Setup scores](results/phase4/fig_scores.png)

**Seed 3 barely has a queue.** B1's mean waits on seed 3 are 4–15 min, against 36–645 min on
seeds 1–2, so a few minutes' difference reads as a ratio of 1.2–2.0. Every setting sits near
or above 1 on seed 3, including runs that never boosted, and that pulls every score toward 1.
On seeds 1–2 alone, the 120-minute score is 0.78.

![Ratio of mean wait to B1, every setting and workload](results/phase4/fig_ratios.png)

### 3.5 What the spells do

This compares jobs already waiting when a spell began with the same jobs under B1
(`evaluation/favored.py`, `results/phase4/favored.json`). These jobs are chosen by the queue
before the spell, not by how they fared.

The grouping first planned in SPEC §9.6, jobs whose wait was *mostly* inside a spell, selects
on the outcome. A job the boost started quickly spent most of its short wait in the spell,
while one that still waited long did not. That grouping shows medium jobs at ×0.07, against
×0.70 here.

| Setting | Medium jobs, medium spell | Others, medium spell | Large jobs, large spell | Others, large spell |
|---|---|---|---|---|
| tight 0 | 0.58 | 1.17 | 1.66 | 1.06 |
| tight 30 | 0.63 | 1.00 | 1.47 | 0.94 |
| tight 60 | 0.62 | 0.91 | 1.45 | 0.92 |
| **tight 120** | **0.70** | **1.05** | **1.27** | **0.83** |
| tight 240 | 0.84 | 0.97 | 1.35 | 1.32 |
| tight 480 | 0.91 | 0.91 | 1.18 | 0.97 |
| middle 60 | 0.73 | 1.00 | 1.52 | 1.10 |
| loose 60 | 0.78 | 1.06 | no large spell | |

At A4-tight-120:
- **Medium spells help their targets.** 4,265 medium jobs waited 14.0 h against 20.2 h under
  B1. 3,330 waited less and 931 more, saving 26,200 job-hours net.
- **The other jobs pay part of it.** The 16,719 other jobs waiting when a medium spell began
  waited ×1.05 (12,100 job-hours lost), so medium spells net about 14,100 job-hours.
- **Large spells do not help large jobs.** 385 large jobs waited 30.4 h against 24.0 h
  (138 less, 246 more), and so at every setting (×1.18–1.66). The medium spells, about three
  times as frequent, push large jobs back. A 60-minute spell also seldom frees enough nodes at
  once for a large job.
- **A spell does not clear its class's backlog.** The median medium wait was 342 min at the
  trigger (target 120) and 327 min at the return. It ended under target after 7% of spells,
  and 75% of medium spells began at the first chance after stabilizing. Under a standing
  queue the policy runs a 190-minute cycle: 60 min boosted, 120 min on B1, 10 min to trigger
  again.
- **No backlog lands in the stabilization period.** Jobs whose wait was mostly there waited
  ×0.82 of their B1 waits.
- **Floods hold the trigger off.** In `alt`'s flood blocks, medium waits stay at 2–4 times
  the target with no spell, because medium jobs are under 10% of the queue.
- **Time:** on the measured days, medium was favored 13% of the time and large 4%; 35% was
  stabilizing and 48% armed.

![Targeted jobs during spells](results/phase4/fig_targeted.png)

![A4-tight-120 on D-alt-s1 and D-over-s1](results/phase4/fig_timeline.png)

### 3.6 Setup conclusion

On these workloads, the strategy does what it was designed to do for medium jobs, at a modest
cost to other jobs. Over all jobs it is ahead of B1, but not beyond noise. Large boosts hurt
the jobs they aim at. This is a setup result, tuned on these workloads; the tests judge it.

## 4. Five-day tests (Phase 5)

### 4.1 Design

SPEC §10 sets the design. It was approved on 2026-11-28 with two choices by request: test
only the medium-only variant (T-A), and use plain B1 as the bar (T-B).

| Item | Setting |
|---|---|
| Question | Does the setup's choice beat B1 beyond noise on new months? Do the medium jobs it targets wait less? What do the other jobs, large jobs above all, pay? |
| Workloads | `T-nat` (five natural days), `T-shift` (one pattern a day: nat, acct, alt, over, nat) and `T-over` (60 bursts over five days) × seeds 1–3, from weeks 13–19 and 21–23 (April to June). Warm start, 12 h lead-in, five measured days (Monday to Friday), 24 h lead-out. Measured jobs: `T-nat` 16.2k–19.4k, `T-shift` 32.8k–36.7k (over half on its flood day), `T-over` 15.6k–19.4k |
| Policies | B1, the bar, without the policy hook; A4M-tight-120, the setup's choice with the large state removed, since large boosts never helped large jobs in the setup |
| Runs | 2 policies × 9 workloads + 12 repeats (both policies, three runs on seed 1 of each kind) = 30 |
| Noise band | Per kind, the larger relative range of mean wait over the three seed-1 runs of B1 and of A4M |
| Pass rule | Effective on a kind if, on every judged seed (at least two), mean wait is below B1's by more than the noise band and the guards of §3.2 hold. A workload where B1's mean wait is under 30 minutes is calm: reported but not judged (T-E) |
| Answer | **Yes:** effective on `T-shift` and `T-over`, and on `T-nat` within the noise band of B1 or better. **Partly:** effective on only one of `T-shift` and `T-over`, or on both but worse than B1 on `T-nat`. **No:** otherwise |
| Also reported | Per-kind geometric-mean ratio, the size classes, the targeted jobs, each `T-shift` day on its own |

### 4.2 Runs

All 30 runs passed their checks at the first attempt; none was rerun or excluded.
- **Pilot:** the six `T-shift-s1` runs went first, at once, to measure time and memory. Then
  the other 24 ran twelve at a time.
- **Size:** 83–149 min real time per run (`T-nat` 83–95, `T-over` 87–103, `T-shift` 100–149)
  and up to 2.0 GB of memory.
- **A4M checks:** all 15 A4M runs logged every tick on both sides, applied every switch, and
  replayed exactly. Each had only medium spells, 6–20 per run.

### 4.3 The answer: no

`results/phase5/comparison.json`, by `evaluation/verdict.py`:

| Workload | B1 mean wait (min) | A4M (min) | A4M / B1 | Judged | Guards failing |
|---|---|---|---|---|---|
| `T-nat-s1` | 14.6 | 23.4 | 1.60 | calm | small, Jain |
| `T-nat-s2` | 23.5 | 54.9 | 2.34 | calm | small, large, utilization, Jain |
| `T-nat-s3` | 56.5 | 64.5 | 1.14 | yes | large, Jain |
| `T-shift-s1` | 46.7 | 60.1 | 1.29 | yes | small |
| `T-shift-s2` | 63.7 | 37.3 | **0.59** | yes | none |
| `T-shift-s3` | 280.3 | 232.5 | **0.83** | yes | none |
| `T-over-s1` | 110.8 | 118.2 | 1.07 | yes | large |
| `T-over-s2` | 101.2 | 117.5 | 1.16 | yes | small, large, Jain |
| `T-over-s3` | 92.3 | 107.3 | 1.16 | yes | small |

| Kind | Noise band | Geometric-mean ratio | Verdict |
|---|---|---|---|
| `T-nat` | 1.01 | 1.62 | not judged: one judged seed |
| `T-shift` | 0.43 | 0.85 | not effective |
| `T-over` | 0.09 | 1.13 | not effective |

- **`T-shift`:** A4M waited less than B1 on seeds 2 and 3, but by less than the band: ×0.59
  is 41% below, against a band of 43%. On seed 1 it waited more, and small jobs' guard
  failed.
- **`T-over`:** A4M waited more on all three seeds, beyond the band on seeds 2 and 3, and a
  class guard failed on every seed.
- **`T-nat`:** B1's matrix runs on seeds 1 and 2 are calm, which leaves one judged seed.
  B1's three seed-1 runs waited 14.6, 46.4 and 52.8 min, so the calm call itself is noisy.
  Read on their mean (38 min) instead, seed 1 is judged and `T-nat` fails its guards on both
  judged seeds. The answer is no either way.

A4M is effective on neither `T-shift` nor `T-over`, so the answer is **no**. No workload beats
B1 beyond noise, and a guard fails on 7 of 9.

![Mean wait, B1 against A4M-tight-120](results/phase5/fig_mean_wait.png)

### 4.4 Who gained and who paid

| Geometric mean over 3 seeds, A4M / B1 | `T-nat` | `T-shift` | `T-over` | Setup (12 workloads) |
|---|---|---|---|---|
| All jobs | 1.62 | 0.85 | 1.13 | 0.85 |
| Small | 2.14 | 0.86 | 1.25 | 0.86 |
| Medium | 0.76 | **0.41** | **0.49** | 0.75 |
| Large | 1.56 | 1.07 | 1.39 | 1.33 |

- **Medium jobs gained** on 8 of 9 workloads, to 0.26–0.91 of their B1 waits.
- **Large jobs paid** on 8 of 9, up to ×1.96 (`T-over-s1`), as in the setup, although A4M
  never boosts large jobs. The large-class guard failed on 4 workloads.
- **Small jobs paid** on 6 of 9, up to ×3.53 (`T-nat-s2`). In the setup they gained (×0.86).
  Since small jobs are most of the jobs, this is what sets the mean: the small guard failed
  on 5 workloads.
- **Fairness and utilization:** Jain's index fell by more than 0.05 on 4 workloads: the
  three `T-nat` workloads and `T-over-s2`. Utilization fell by more than a point only on `T-nat-s2`.

![Ratio of mean wait to B1, every workload and size class](results/phase5/fig_ratios.png)

### 4.5 What the medium spells did

`results/phase5/favored.json`, the jobs already waiting when a medium spell began, against the
same jobs under B1 (as in §3.5):

| Kind | Medium jobs | Their ratio | Net job-hours | Other jobs | Their ratio | Net job-hours |
|---|---|---|---|---|---|---|
| `T-nat` | 916 | 0.69 | +1,600 | 3,659 | 1.83 | −12,100 |
| `T-shift` | 391 | 0.39 | +2,900 | 2,014 | 0.72 | +8,700 |
| `T-over` | 1,186 | 0.45 | +9,900 | 6,155 | 1.58 | −20,700 |
| **All 9** | 2,493 | **0.48** | +14,300 | 11,828 | **1.30** | −24,100 |
| Setup (A4-tight-120) | 4,265 | 0.70 | +26,200 | 16,719 | 1.05 | −12,100 |

- **The boost works better for medium jobs than in the setup:** ×0.48 against ×0.70.
- **The other jobs pay far more:** ×1.30 against ×1.05. Over the nine workloads the spells
  lost about 9,800 job-hours net, where the setup's gained about 14,100.
- **The test months' medium jobs are different.** Medium jobs are 4–10% of the jobs, against
  6–22% in the setup. 63–66% of them have limits over 24 h, against 43–63%, and 8–10% are
  short, against 28–42%. A boost that starts long medium jobs keeps their cores and memory
  for a day or more, so it plausibly delays the others for longer. This was not tested
  directly.
- **`T-shift`'s gain is mostly outside the spells.** The jobs that waited mostly while A4M
  was armed, running plain B1, waited ×0.86 of their B1 waits (about 31,000 job-hours). That
  is either the queue the spells left behind or run-to-run noise, and with a band of 0.43
  the runs cannot tell them apart.
- **Spells were rarer than in the setup:** 80 on the measured days, 1.8 a day (`T-nat` 2.3,
  `T-shift` 0.9, `T-over` 2.1). Medium was favored 7% of the time (setup 13%), stabilizing
  14%, armed 78%.
- **Spells still seldom clear the backlog.** The median medium wait was 156 min at the
  trigger (target 120) and 205 min at the return. 22% of spells ended below target, and 34%
  began at the first chance after stabilizing.
- **The share-of-wait grouping flatters the spell again:** it puts medium jobs at ×0.06.

![Targeted jobs during medium spells](results/phase5/fig_targeted.png)

### 4.6 `T-shift` day by day

| A4M / B1, jobs submitted that day | Seed 1 | Seed 2 | Seed 3 |
|---|---|---|---|
| Monday, nat | 0.97 | 0.89 | 0.89 |
| Tuesday, acct (one account, half the load) | 6.75 | 0.08 | 1.04 |
| Wednesday, alt (flood and large blocks) | 1.10 | 0.68 | 0.85 |
| Thursday, over (bursts) | 0.62 | 0.83 | 0.75 |
| Friday, nat | 0.23 | 0.31 | 0.56 |

- **The one-account day swings either way.** Its ratio runs from 0.08 to 6.75 across seeds,
  and across seed 1's three A4M runs its mean wait ran from 20 to 186 min.
- **On Thursday and Friday A4M waited less on every seed.** The gain is largest on the last
  day, after four days of spells, which fits a carried-over queue more than the day's own
  pattern.

![T-shift day by day](results/phase5/fig_shift_days.png)

### 4.7 Test conclusion

On new months, the setup's choice does not beat B1. It helps the medium jobs it targets
even more than in the setup, but the other jobs pay more than the medium jobs gain, small
and large jobs alike. The setup's edge over B1 (×0.85) was inside its noise band, and it did
not carry over: here the geometric mean over the nine workloads is ×1.16 (×1.00 over the
seven judged ones), with `T-shift` the only kind below B1, inside its band.

## 5. What has been learned

1. **The answer for the revised strategy is no.** A4M-tight-120 beat B1 beyond noise on no
   test workload, and the guards failed on 7 of 9. The setting was chosen within noise on two
   days of January to March, and its edge did not survive five days of April to June.
2. **Boosting medium jobs works for them.** Medium jobs already waiting when a medium spell
   began waited 0.58–0.91 of their B1 waits at every setup setting, and 0.39–0.69 in every
   test kind.
3. **What the others pay depends on the jobs.** In the setup the other jobs waiting then
   waited ×1.05; in the tests ×1.30, where the medium jobs were fewer and mostly long.
4. **Boosting large jobs does not help them, and medium boosts cost them.** A short boost
   seldom gets a large job started. Even with no large state, large jobs waited longer on 8
   of 9 test workloads.
5. **The mean is set by the majority.** Small jobs are 71–91% of the jobs. The setup's best
   setting was the one where small jobs also gained (×0.86); in the tests they lost on 6 of
   9 workloads, and so did the mean.
6. **Short spells do not clear backlogs.** In the setup 7% of medium spells ended below
   target, in the tests 22%. The policy mostly cycles rather than corrects.
7. **Measuring the effect needs care.** Noise bands run from 0.22 to 0.69 on two-day
   workloads and from 0.09 to 1.01 on five-day ones. Calm workloads turn minutes into large
   ratios, and whether a workload counts as calm can itself depend on the run. Picking jobs
   by how much of their wait fell in a spell flatters the spell (×0.06–0.07 against
   ×0.48–0.70 for the jobs waiting when it began).

## 6. Limitations

- **Simulator noise.** Repeats of the same run differ by 22–69% on two-day workloads and
  9–101% on five-day ones. Paired comparisons and noise bands account for it, but a single
  run per seed still carries it, and on `T-nat` the band is wider than any effect.
- **Known simulator issues,** reported per run and allowed by the checks: completions and
  submissions a few seconds late at busy instants, and rare lost finish events or early
  finishes (`sim/README.md`).
- **The policy hook was not controlled.** B1 runs without the hook and every adaptive run
  with it, ticking every 10 minutes. Only the hook switched off was checked against the
  unpatched simulator. The tests kept plain B1 as the bar by request, so the hook's own
  effect, if any, is part of A4M's results.
- **Two setup choices overrode the fixed rule:** tight over loose, and 120 over 240 min. In
  both cases every setting was within the noise band. Both overrides are recorded next to the
  rule's pick in `results/phase4/selection.json`.
- **One setting tested.** Only A4M-tight-120 ran in the tests (T-A). A looser target or a
  longer stabilization period fires less and might cost the other jobs less; that was not
  tested.
- **The calm rule reads one run.** `T-nat` lost a judged seed because B1's matrix run was
  calm while its repeats were not. Read the other way, the answer is the same.
- **Setup tuned on 12 workloads,** one of whose three seeds had little queue.
- **The warm start is an approximation.** It carries the same share of memory into the
  measured days as a 7-day lead-in (0.208 against 0.209 over 8 seeds), but a simulated
  comparison with a 48 h lead-in found it busier (memory 0.90 against 0.81). It was kept on
  request.
- **One trace, thinned.** All workloads come from one site's six months, keeping a few percent
  of its jobs, so accounts have few jobs each. Fair share under B1 has little history in a
  run of a few days; the warm start and lead-in help only partly.
- **Placement fixed, single-node jobs only,** by design (SPEC §1).
- **One comparator.** Every setting is compared with B1 only, the setting it builds on.

## 7. Reproducing

From `ver_0.3/` with the pinned checkouts in `third_party/` and the trace in `dataset/`.

Common:

```
docker build -f sim/Dockerfile -t slurmsim:v03 .            # simulator image with the policy hook
.venv/bin/python -m sim.weights render                      # config/priority/ (B1, B1M, B1L)
```

Setup (Phase 4; `config/evaluation_setup.yaml`):

```
.venv/bin/python -m workloads.build D --seeds 1 2 3
.venv/bin/python -m sim.phase4_checks --part all            # warm start, B1M/B1L, A4 slice
.venv/bin/python -m sim.batch --config config/evaluation_setup.yaml --workloads all \
    --policies B1,A4-tight-60,A4-middle-60,A4-loose-60 --with-repeats --parallel 12
.venv/bin/python -m sim.batch --config config/evaluation_setup.yaml --stage 2 --workloads all --parallel 12
.venv/bin/python -m evaluation.metrics --config config/evaluation_setup.yaml --collect
.venv/bin/python -m evaluation.select --stage 1             # and --stage 2: selection.json
.venv/bin/python -m evaluation.favored --config config/evaluation_setup.yaml
.venv/bin/python -m evaluation.figures_setup                # results/phase4/fig_*.png
```

Tests (Phase 5; `config/evaluation_test.yaml`):

```
.venv/bin/python -m workloads.build T --seeds 1 2 3
.venv/bin/python -m sim.phase5_checks --hours 36            # A4M slice check
.venv/bin/python -m sim.batch --config config/evaluation_test.yaml --workloads all --with-repeats --parallel 12
.venv/bin/python -m evaluation.metrics --config config/evaluation_test.yaml --collect
.venv/bin/python -m evaluation.verdict                      # comparison.json: the answer
.venv/bin/python -m evaluation.favored --config config/evaluation_test.yaml
.venv/bin/python -m evaluation.figures_test                 # results/phase5/fig_*.png
```

Run sizes: a two-day `D` run takes 1–2.5 hours and up to 1.5 GB. A five-day `T` run takes
83–149 min and up to 2.0 GB. Twelve run at once.

## 8. Where things are

| What | File |
|---|---|
| Specification, plan, status, decisions and findings | `SPEC.md` (revised strategy: §9; tests: §10), `PLAN.md`, `PROGRESS.md` |
| Setup metrics, choice of setting, spell analysis, figures, checks | `results/phase4/metrics.csv`, `selection.json`, `favored.json`, `fig_*.png`, `*_check.json` |
| Test metrics, answer, spell analysis, figures, checks | `results/phase5/metrics.csv`, `comparison.json`, `favored.json`, `fig_*.png`, `a4m_slice_check.json` |
| Workload summaries | `results/workloads/` (`summary.csv`, `D_days.csv`, `D_bursts.csv`, `T_days.csv`, `T_bursts.csv`) |
| Run logs (every attempt) | `results/phase4/batches.jsonl`, `results/phase5/batches.jsonl` |
| Simulator notes and known issues | `sim/README.md` |

## 9. Glossary of codes

**Workloads.** A workload is named `<set>-<pattern>-s<seed>`, as in `D-alt-s1` or
`T-shift-s2`. Each seed draws different jobs from the same pool.

| Code | Meaning |
|---|---|
| `D` | Setup workloads: a warm start, a 12 h lead-in, two measured days and a 24 h lead-out, from weeks 1–12 (January to March). |
| `T` | Test workloads: the same frame with five measured days, from weeks 13–19 and 21–23 (April to June). |
| `nat` | Natural traffic: real jobs, keeping their time of day. |
| `acct` | One account, the pool's top account, supplies half the load. |
| `alt` | Alternating blocks: 6 h blocks alternate a small-job flood and large jobs, on a 60% natural base. |
| `over` | Overlapping bursts: 1–3 h bursts of one size class each (small, medium, large in turn), on a 60% natural base. |
| `shift` | `T` only: one pattern a day: nat, acct, alt, over, nat. |
| `flood`, `lglong`, `mem` | A small-job flood, large-long jobs, and memory-heavy medium jobs. Built for `D` but not evaluated (§3.1). |

**Policies.**

| Code | Meaning |
|---|---|
| `B1` | Typical site setting: the example on Slurm's multifactor priority page, in which fair share dominates (10,000), and age and job size add 1,000 each. The baseline and the bar. |
| `B1M`, `B1L` | B1 plus a 5,000-point boost for **M**edium or **L**arge jobs: the states A4 switches into. |
| `A4` | When a class's waiting jobs have waited past a target, boost it for 60 minutes, return to B1, then hold B1 for a stabilization period. |
| `A4-<level>-<T>` | An A4 setting. Level `tight` (targets medium 2 h, large 6 h), `middle` (4 h / 12 h) or `loose` (8 h / 24 h); `T` is the stabilization period in minutes. A4-tight-120 is the setup's choice. |
| `A4M-tight-120` | A4-tight-120 with the large boost removed, so only medium is boosted. The policy under test. |

**Other codes.**

| Code | Meaning |
|---|---|
| `sm-`, `med-`, `lg-` with `short`, `med`, `long` | The 9 job classes. Size is the larger of a job's CPU and memory share of a node: small up to 1/16 (2 cores, 8 GB), medium up to 1/4 (8 cores, 32 GB), large above. Time limit: short up to 4 h, medium up to 24 h, long up to 7 days. `lg-long` is a large job with a limit over 24 h. |
| `armed`, `active`, `stabilizing` | A4's phases: waiting for a trigger; a 60-minute spell in B1M or B1L; the hold on B1 after it. |
| `T_stable` | The stabilization period after each spell, in minutes. |
| noise band | Per pattern or kind, the larger relative range (max − min) / mean of mean wait over three runs of the same workload and policy. A difference inside it is not counted. |
| guards | Per workload against B1: no size class's mean wait more than 25% higher, utilization at most 1 point lower, Jain's index over accounts at most 0.05 lower. |
| judged, calm | In the tests, a workload is judged when B1's matrix run has a mean wait of 30 min or more; below that it is calm, reported but not judged. |
| `w_c` | The median wait of class *c*'s waiting jobs: what the trigger compares with the target. |
| S-A … S-G, T-A … T-G | The design questions for the setup (SPEC §9.9) and the tests (SPEC §10.8), with their answers. |
| matrix, repeat, repeat2, pilot | Run roles: a workload's main run under a policy; the two extra runs of the same, for the noise band; the first runs, made to check time and memory. |
