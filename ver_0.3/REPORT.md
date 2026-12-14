# REPORT — Adaptive Slurm priority weights (ver_0.3)

This report covers two strategies built on a typical site setting, B1:
- **short priority boosts** (the revised strategy, A4): the setup on two-day workloads, which
  chose the setting (Phase 4), and the five-day tests of that setting on months the setup never
  saw (Phase 5);
- **selective reservations against starvation** (SR), on a smaller copy of the trace's own
  cluster, replaying the trace in its own order (Phase 6).

The workloads and experiments of the earlier design are left out. §1 describes the parts of
the system the boost strategy uses, and §5 what Phase 6 changed. The two strategies ran on
different clusters and workloads and answer different questions; they are not compared with
each other (requested). All paths are relative to `ver_0.3/`, and the codes are explained in
§10.

The workloads are adapted from the CC-IN2P3 2024 Workload Dataset (Cochard & Simon,
[doi:10.5281/zenodo.18668107](https://doi.org/10.5281/zenodo.18668107)), licensed under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); [NOTICE.md](NOTICE.md) lists the changes.

**Status, 2026-12-07.** Complete.
- **Boosts:** the setup chose a setting, the tests judged it on new months, and the answer is
  **no** (§4.3, SPEC §10.6).
- **Selective reservations:** the answer is **no** for both policies tested, SR-4 and SR-M4
  (§5.6, SPEC §11.9). Three variants that keep reservations for medium and large jobs, run after
  the answer, were each better than the bar on one or two seeds of three (§5.8).

## Summary

### Boosts (Phases 4–5)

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

### Selective reservations (Phase 6)

> A controller gives backfill reservations, and the front of the queue, only to jobs
> starving by their class's measure. Compared with the best wait-time weights, can it shorten
> the longest waits in each size class without raising any class's mean wait past the guards?
> (SPEC §11.1)

**The strategy (SR).** Selective reservation, built from Slurm's own parts: no job may hold a
backfill reservation (`bf_min_prio_reserve`) until the controller promotes it, once it has
waited past its class's threshold. A promoted job also goes to the front of the queue. SR-4, as
tested, promotes medium jobs at 4 h and large jobs at 12 h, and never small jobs. Starvation is
measured by each size class's tail wait, the mean wait of its longest-waiting 1% of jobs.

**Initial test (`R-0303`, two days): the bar is W2.** Of three age-weight settings, W2 (age
closes the fair-share range after 8 h) tied the others and had no guard failure. The first SR-4,
which promoted every class at 4 h, was better than W2 on one seed of three.

**Tests (`R-0405`, a week): the answer is no.** SR-4 and its medium-only form, SR-M4, were worse
than W2 on all three seeds, and worse than B1.
- **They cut the small and medium tails** (SR-4 to 0.69 and 0.44 of W2's, SR-M4 to 0.45 and
  0.47) **but raised the large tail** 2.5 and 4 times, and the large mean-wait guard failed on
  every seed.
- **The cause is the reservation rule.** A job not yet promoted cannot reserve, so large jobs
  waited out the 12 h threshold. Promoted jobs then started within an hour or two.
- **W2 itself adds little to B1 here:** better on one seed, worse on one.

**Variants: reservations kept for medium and large jobs.** When only small jobs lose their
reservations and promotion only moves a job to the front, most of the large loss goes.
SR-4L8-NS, which promotes large jobs at 8 h, was better than W2 on two seeds of three with no
guard failure, the best on this window; on the third, four large jobs of one account set the
large tail at 10 h against W2's 7 h. These variants were shaped by the tests' results on the
same window.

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

## 5. Selective reservations against starvation (Phase 6)

Phase 6 changes the question, the cluster and the workloads (SPEC §11). It is not compared with
the boost strategy of §2–§4 (requested): selective reservations are judged against wait-time
weights, with B1 as a baseline.

### 5.1 Question and setting

> A controller can give backfill reservations, and the front of the queue, only to jobs that
> are starving by their class's measure. Compared with the best wait-time weights, can it
> shorten the longest waits in each size class without raising any class's mean wait past the
> guards? (SPEC §11.1)

| Part | What | Where |
|---|---|---|
| Cluster `htc32` | A 1/32 copy of the trace's htc nodes, where 99.6% of its jobs ran: 6 nodes of 64 cores and 284 GB, and 2 nodes of 112 cores and 574 GB, in one partition (608 cores, 2,852 GB) | SPEC §11.2, `config/clusters.yaml` |
| Size classes | The three QOS, scaled to the 64-core node: small up to 4 cores and 17.75 GB, medium up to 16 cores and 71 GB, large above. Starvation is measured per size class | SPEC §11.2, `config/classes_htc.yaml` |
| Workloads `R` | The trace replayed in its own order. The jobs running and waiting at the start of a 12 h lead-in come first; then every job at its real submit time through the measured days and a 24 h lead-out. Each job is kept with probability 1/28, about 1.09 times the trace's own load on this cluster | SPEC §11.2, `workloads/replay.py`, `config/replay.yaml` |
| Tail wait `S_c` | The starvation measure: the mean wait of a class's longest-waiting 1% of measured jobs, and at least 5 jobs. Also reported: the 99th percentile, the longest wait, the jobs over 4 h and 8 h, and every class by account | SPEC §11.4, `evaluation/metrics.py` |
| Bar `W*` | The best of three age-weight settings in the initial test: W2 | SPEC §11.5, §11.8 |
| Baseline | B1, the weights every SR policy starts from; run in the tests only (requested) | SPEC §11.9 |
| Backfill window | 7 days for every policy (`bf_window=10080`), the longest time limit (R-F) | SPEC §11.11 |

**The age-weight settings (`W`).** Each is B1 with only its two age keys changed. Fair share
spans 0–10,000 points in all of them.

| Setting | `PriorityWeightAge` | `PriorityMaxAge` | Points after 1 h / 4 h / 10 h / 24 h |
|---|---|---|---|
| B1 | 1,000 | 14 days | 3 / 12 / 30 / 71 |
| W1 | 10,000 | 24 h | 417 / 1,667 / 4,167 / 10,000 |
| W2 | 10,000 | 8 h | 1,250 / 5,000 / 10,000 / 10,000 |
| W3 | 20,000 | 4 h | 5,000 / 20,000 / 20,000 / 20,000 |

### 5.2 The strategy (SR) and the mechanism

**The idea.** Selective reservation (Srinivasan, Kettimuthu, Subramani and Sadayappan, JSSPP
2002): backfill runs without reservations, and a job gets one only once it is starving. The
rest of the queue packs freely. Here "starving" is time waited past a class threshold, not
slowdown: limits run to 7 days while many jobs end in minutes.

**In Slurm.** Two native parts do this:
- `SchedulerParameters=bf_min_prio_reserve=1000000`: a job below that priority gets no backfill
  reservation, and does not stop the main scheduler from starting the jobs behind it. No B1
  priority is above 13,000.
- Promotion: every 10-minute tick, the controller sets each waiting job of a promoted class
  that has passed its threshold to priority 1,000,000 plus its minutes waited, so promoted jobs
  lead the queue, oldest first, and may reserve. A job stays promoted until it starts.

**Policies.** All SR policies use B1's weights.

| Policy | Promoted at | Who may hold a reservation | Where it ran |
|---|---|---|---|
| SR-4 (first version) | every class at 4 h | promoted jobs only | initial test; `R-0405` as a record |
| **SR-4L12** (SR-4 as tested) | medium 4 h, large 12 h, small never | promoted jobs only | tests |
| **SR-M4** | medium 4 h; small and large never | promoted medium jobs only | tests |
| W2-NS | none (W2's weights) | medium and large jobs, from submission | variant (§5.8) |
| SR-4L12-NS | medium 4 h, large 12 h | medium and large jobs, from submission | variant (§5.8) |
| SR-4L8-NS | medium 4 h, large 8 h | medium and large jobs, from submission | variant (§5.8) |

**Mechanism changes** (SPEC §11.7, `sim/patches/policy_hook.patch`, `controller/policy.py`):
- the snapshot adds each waiting job's priority and planned start;
- `decision.json` can carry `priorities`, which the hook sets directly on each job still
  waiting, so multifactor leaves them;
- `sim/prepare_run.py` writes `bf_min_prio_reserve` for SR, and the variants' per-QOS threshold
  (§5.8).

**Checks** (`sim/phase6_checks.py`, `results/phase6/*_check.json`), all passed:
- **Apply:** a promoted job kept its priority while it waited and held a planned start, and in
  4,201 snapshots no other waiting job held one.
- **Hook off:** the rebuilt image differs from the previous one by a mean start shift of 1.2 s,
  within each image's own run-to-run shift (up to 1.9 s).
- **SR-4 on the whole of `R-0303-s1`:** every tick logged on both sides, replay exact, all
  3,388 priority settings applied, run check clean.

### 5.3 Initial test (`R-0303`): the bar is W2

**Workload `R-0303`** (Sun 3 – Mon 4 March 2024, two measured days), seeds 1–3: 23.3k–23.7k
jobs per seed, 4.5k–4.7k measured (small 78%, medium 19–20%, large 2.2–2.7%). Two accounts send
95–97% of the large jobs. Under B1 on seed 1, the tails are small 5.6 h, medium 6.6 h and
large 20.2 h, and 52% of the large jobs wait over 4 h.

**Runs.** W1–W3 and SR-4 on the three seeds, and W2 and SR-4 twice more on seed 1: 16 runs, all
passing (48–49 min each, up to 1.23 GB). The first batch used Slurm's one-day backfill window.
There, five promoted 500 GB jobs that only fit a 112-core node had their earliest start 3–6
days ahead, got no reservation, and in one run never started. All 16 were rerun with the 7-day
window (R-F).

**Choosing `W*`.** The score is the geometric mean, over the judged pairs of workload and class,
of `S_c` divided by W2's. Seed 1's noise bands were small 66%, medium 19%, large 7% (mean 31%).

| Setting | Score against W2 | Guard failures against W2 |
|---|---|---|
| W1 | 0.93 | 1 |
| **W2** | **1.00** | **0** |
| W3 | 0.92 | 3 |

All three are within the mean band, so they tie, and W2 has the fewest guard failures. **W2 is
the bar,** accepted 2026-12-06. Age closes the fair-share range after 8 h.

**SR-4 against W2** (tail wait in hours, SR-4 vs W2; SR-4 here still promoted every class at
4 h):

| Workload | small | medium | large | Guards failed | Verdict |
|---|---|---|---|---|---|
| `R-0303-s1` | 6.7 vs 8.8 | 8.0 vs 6.8 | 12.7 vs 20.2 (−37%) | none | **better** |
| `R-0303-s2` | 1.6 vs 8.1 (−81%) | 4.4 vs 4.3 | 51.0 vs 11.1 (+361%) | large mean wait, Jain | **worse** |
| `R-0303-s3` | 1.0 vs 3.1 (−68%) | 5.6 vs 5.4 | 24.4 vs 36.4 (−33%) | Jain | **worse** |

- **Mean wait over all jobs** was lower under SR-4 on every seed: 20.0 / 14.6 / 13.7 min against
  26.5 / 26.4 / 21.1.
- **The large tail is a few jobs of one account.** account021's 500 GB jobs waited 2.5 h each
  under W2 and 51 h under SR-4 on seed 2, and 53 h against 33 h on seed 3. A second run of
  seed 2 with the same inputs put both policies near 34–35 h, so that class moves by a factor
  of 3 between runs.
- **Both Jain failures are account098,** the main large-job account: its mean bounded slowdown
  rose from 8.3 to 15.1 and from 12.7 to 19.1, while the median account stayed at 1.0.

![Initial test: tail wait by class](results/phase6/fig_tails_initial.png)

### 5.4 Changes before the tests

- **Small jobs are never promoted** (requested). On `R-0405`, SR-4 promoted 9–19k jobs a run on
  two seeds, almost all the small jobs of one heavy account that fair share was holding back.
  That pushed medium and large mean waits up 2–6 times.
- **The large threshold was tuned** on `R-0303` against W2's runs (9 runs), with medium at 4 h:

  | Large promoted at | Tail ratio to W2, small / medium / large | Score | Guard failures |
  |---|---|---|---|
  | 8 h | 0.13 / 0.86 / 1.53 | 0.56 | 3 |
  | 12 h | 0.12 / 0.64 / 0.95 | 0.42 | 3 |
  | 16 h | 0.11 / 0.68 / 1.49 | 0.48 | 3 |

  The fixed rule picked 16 h (within the band of 12 h, and the longer threshold on a tie).
  **12 h was chosen instead, on request:** it was the only candidate whose large tail was not
  longer than W2's. This is **SR-4L12**, the SR-4 of the tests.
- **SR-M4 was added** (requested): medium jobs only, at 4 h.

### 5.5 The test window and the rules

**Window `R-0405`** (Fri 5 – Thu 11 April 2024: a 12 h lead-in, seven measured days and a 24 h
lead-out), seeds 1–3: about 43k jobs per seed. Per seed, about 31k small, 840–880 medium and
118–146 large measured jobs.
- **How it was picked:** a scan of 114 week-long windows (`workloads/scan_weeks.py`) for at
  least 100 large jobs that do real work, at least 3 large accounts, no medium or large class
  over 70% one account, and a load of at least 0.8. `R-0405` had the most accounts per medium
  and large class.
- **Its catch:** account035 sends 47% of the small jobs (1 core, 3 GB, about 80 minutes each;
  30–32% of the measured core-hours). On seeds 1 and 3 (utilization 0.89–0.91) fair share holds
  them back and the small queue saturates; seed 2 (0.85) does not. So the small class's tail
  mostly measures this one account.
- **History:** the window was set aside for this, and `R-0123` (January, with a cap on the
  small class's top account) was built and its runs started, then stopped on request before any
  finished. Once SR stopped promoting small jobs, the tests ran on `R-0405` after all.

**Runs.** 38 on `R-0405`, all passing their checks (102–120 min each, up to 2.0 GB): W2, SR-4,
SR-4L12, SR-M4 and the three variants of §5.8 on the three seeds and twice more on seed 1; B1
on the three seeds. Only the variants' first launch failed (§5.8).

**Pass rules** (fixed before the runs, SPEC §11.9), each policy against W2 on each seed:
- **Noise band** `b_c`: per class, the larger relative range of `S_c` over the three seed-1 runs
  of W2 and of the policy.
- **Judged class:** W2's tail wait there is at least 2 h.
- **Better:** no judged class's `S_c` above W2's by more than `b_c`, at least one below by more
  than `b_c`, and the guards hold: no class's mean wait more than 25% above W2's (unless the rise
  is 10 minutes or less), utilization at most 1 point lower, Jain at most 0.05 lower.
- **Worse:** a judged class above by more than `b_c`, or a guard fails. Otherwise neither.
- **Answer:** yes if better on all three seeds; partly on one or two; no on none.
- **Against B1:** the same rule with B1 in W2's place, reported beside the answer.

### 5.6 The answer: no

`results/phase6/comparison.json`, by `evaluation/sr_tests.py`. Seeds 1 / 2 / 3, each as small /
medium / large:

| Policy | Tail `S_c` (h) | Mean wait (min) | Utilization | Jain |
|---|---|---|---|---|
| B1 | 29.8/19.5/7.5 · 9.9/11.3/5.0 · 26.8/18.0/6.4 | 358/64/94 · 37/53/50 · 250/92/70 | 0.904 · 0.847 · 0.892 | 0.39 · 0.44 · 0.32 |
| W2 | 28.5/14.7/7.4 · 10.0/10.9/5.2 · 30.5/16.9/7.0 | 304/55/76 · 40/46/58 · 265/92/77 | 0.908 · 0.847 · 0.892 | 0.44 · 0.43 · 0.34 |
| SR-4L12 | 16.4/6.7/16.0 · 8.6/5.4/13.8 · 20.2/6.6/18.9 | 154/133/361 · 16/69/144 · 94/115/349 | 0.912 · 0.849 · 0.896 | 0.56 · 0.21 · 0.29 |
| SR-M4 | 11.6/7.5/37.9 · 7.5/5.6/13.4 · 9.0/6.6/33.6 | 93/135/384 · 14/63/119 · 32/90/370 | 0.918 · 0.849 · 0.900 | 0.51 · 0.28 · 0.30 |

| | SR-4L12 | SR-M4 | W2 |
|---|---|---|---|
| Against W2 (the answer) | worse on all three seeds: **no** | worse on all three seeds: **no** | — |
| Against B1 | worse on all three | worse on all three | better, neither, worse |
| Tail ratio to W2, small / medium / large | 0.69 / 0.44 / **2.49** | 0.45 / 0.47 / **3.98** | — |
| Score against W2 (guard failures) | 0.91 (6) | 0.94 (6) | — |

- **Small and medium tails fell by more than the band on every seed, and the large tail rose by
  more than it.** Guards failed too: large mean wait on every seed (2.0–6.4 h, against W2's
  1.0–1.3 h), medium mean wait on seeds 1 and 2, and Jain on seed 2.
- **The first SR-4** (every class at 4 h, kept as a record) is also worse on all three seeds. Its
  score is lower (0.74), but with 7 guard failures.
- **W2 adds little to B1 on this window:** better on seed 1 (medium tail 24% shorter), neither
  on seed 2, worse on seed 3 (small tail 14% longer). B1's score against W2 is 1.02.

![Tests: tail and mean wait by class](results/phase6/fig_tails_test.png)

### 5.7 Why SR lost the large class

Under SR, only promoted jobs reserve. Medium jobs before 4 h, large jobs before 12 h (under
SR-M4, always) and small jobs start only by backfill, when they happen to fit. Under W2 and B1
every job can reserve.
- **Promoted jobs start soon.** Medium jobs are promoted at 4.1 h (median) and start 0.5–0.6 h
  later; SR-4L12's large jobs are promoted at 12.1 h and start 1.1–2.1 h later. 77–88% of promoted jobs held
  a planned start, and every one started by it. So SR-4L12's large tail is mostly the 12 h of
  waiting for promotion. SR-M4's large jobs never reserve, and its large tail reaches 34–38 h
  on seeds 1 and 3.
- **Fewer jobs starve for long; more wait a while.** Jobs over 4 h per seed, small / medium /
  large:

  | Policy | Seed 1 | Seed 2 | Seed 3 |
  |---|---|---|---|
  | W2 | 10,061 / 28 / 9 | 1,308 / 28 / 13 | 11,546 / 86 / 4 |
  | SR-4L12 | 6,212 / 279 / 65 | 319 / 119 / 28 | 3,681 / 260 / 67 |
  | SR-M4 | 4,930 / 288 / 46 | 288 / 102 / 28 | 728 / 159 / 46 |

  Medium jobs over 8 h: W2 12–62 a seed, the SR policies 0–2. Large jobs over 8 h: W2 0–1,
  SR-4L12 22–54, SR-M4 11–43.
- **The large losses fall on the busy days:** under SR-4L12, large mean waits of 10–13 h on seed
  1's days 5–7 and 10–14 h on seed 3's days 1–2 and 7, against 1–6 h under W2.
- **By account:** the small tail is still mostly account035 (jobs over 4 h over three seeds:
  21.2k under W2, 9.8k under SR-4L12, 5.8k under SR-M4). The extra large waits are spread over
  the large accounts: under SR-4L12, account058 rises from 11 to 38, account013 from 6 to 43,
  account042 from 5 to 24.

![Promotions and time from promotion to start](results/phase6/fig_promotions_test.png)

![The week day by day: mean wait by day of submission](results/phase6/fig_days_test.png)

### 5.8 Variants: reservations kept for medium and large jobs

Requested after the answer, which pointed at the reservation rule. They separate SR's two
parts: who goes first, and who may reserve.
- **Small jobs never reserve:** the small QOS gets `MinPrioThresh=1000000`, Slurm's per-QOS form
  of `bf_min_prio_reserve`. **Medium and large jobs reserve from submission,** as under W2.
- **W2-NS** is W2 otherwise. **SR-4L12-NS** keeps SR-4L12's promotion, which now only moves a
  starving job to the front. **SR-4L8-NS** promotes large jobs at 8 h instead, requested after
  SR-4L12-NS's seed-3 large tail sat at the 12 h threshold.
- **Check:** in SR-4L12-NS's seed-1 runs, of the jobs past 4 h and not promoted, 0 of 9,167 small
  jobs held a planned start, against 60 of 75 medium and 5 of 5 large.
- **Runs:** 15, all passing. The first launch of W2-NS and SR-4L12-NS failed in 2 minutes on
  every run: sacctmgr takes the option only as `MinPrioThresh`, so the small QOS was never
  created. The spelling was fixed and the 10 runs relaunched.

| Policy | Tail `S_c` (h) | Mean wait (min) | Utilization | Jain |
|---|---|---|---|---|
| W2 | 28.5/14.7/7.4 · 10.0/10.9/5.2 · 30.5/16.9/7.0 | 304/55/76 · 40/46/58 · 265/92/77 | 0.908 · 0.847 · 0.892 | 0.44 · 0.43 · 0.34 |
| W2-NS | 29.0/16.5/9.2 · 9.9/8.7/6.9 · 24.5/14.4/6.6 | 285/64/82 · 37/46/72 · 268/79/75 | 0.906 · 0.847 · 0.887 | 0.45 · 0.35 · 0.36 |
| SR-4L12-NS | 26.6/5.2/6.1 · 9.9/4.9/7.1 · 22.4/6.5/11.8 | 278/53/65 · 32/40/63 · 226/55/83 | 0.908 · 0.847 · 0.891 | 0.49 · 0.37 · 0.45 |
| SR-4L8-NS | 26.5/6.0/6.4 · 10.2/4.6/5.1 · 21.9/7.3/10.0 | 264/55/83 · 42/38/58 · 217/55/86 | 0.909 · 0.846 · 0.889 | 0.47 · 0.44 · 0.51 |

| | W2-NS | SR-4L12-NS | SR-4L8-NS |
|---|---|---|---|
| Against W2, seeds 1 / 2 / 3 | neither, worse, better: **partly** | better, worse, worse: **partly** | better, better, worse: **partly** |
| Against B1 | neither, worse, better | better, worse, worse | better, better, worse |
| Tail ratio to W2, small / medium / large | 0.93 / 0.91 / 1.15 | 0.88 / 0.39 / 1.24 | 0.88 / 0.42 / 1.07 |
| Score against W2 (guard failures) | 0.99 (1) | 0.75 (1) | **0.73 (0)** |

- **Small jobs not reserving changes little on its own.** W2-NS's small tail is 0.93 of W2's. So
  the small class's big gain under SR-4L12 and SR-M4 came mostly from medium and large jobs
  not reserving, and the NS variants give most of it back (small ratio 0.88).
- **Keeping reservations for medium and large jobs removes most of the large loss** while
  keeping most of the medium gain: large ratio 1.24 and 1.07, against SR-4L12's 2.49; medium
  0.39 and 0.42. No mean-wait guard fails for either SR variant, and promotions fall to 28–114
  a run (SR-4L12: 151–555).
- **SR-4L12-NS** is better on seed 1. It is worse on seed 2 only by Jain (0.374 against 0.425, a
  drop of 0.051 against a limit of 0.05), and on seed 3 by the large tail (11.8 h against 7.0 h).
- **SR-4L8-NS, the best on this window,** is better on seeds 1 and 2 with no guard failure. On
  seed 3 its large tail is 10.0 h against W2's 7.0 h (42% longer, band 29%). The tail is four
  account013 jobs (20 cores, 25 GB) promoted at 8.2 h, while 22 promoted medium jobs were also
  waiting; they started 0.9–3.8 h later.
- **These variants were designed after the answer, on the same window.** Their results show
  where SR's loss came from; they are not an independent test (§7).

![Every class by account: jobs waiting over 4 h](results/phase6/fig_accounts_test.png)

### 5.9 Phase 6 conclusion

Selective reservations as specified do not beat wait-time weights on `R-0405`: SR-4 and SR-M4
cut the small and medium tails but lengthen the large tail 2.5–4 times, and the answer is
**no**. The loss comes from the reservation rule, not from promotion: under SR, a job that is
not yet promoted cannot reserve, so large jobs wait out their threshold. Keeping reservations
for medium and large jobs and using promotion only to move starving jobs to the front
(SR-4L8-NS) beats W2 on two seeds of three with no guard failure, but on a variant shaped by the
same window's results.

## 6. What has been learned

### Boosts (Phases 4–5)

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

### Selective reservations (Phase 6)

1. **The answer for selective reservations as specified is no.** SR-4 and SR-M4 cut the small
   and medium tails by more than noise on every seed of `R-0405`, but lengthened the large tail
   2.5–4 times and failed the large mean-wait guard on every seed.
2. **On this window, who may reserve mattered more than who goes first.** Under SR a job that is not yet
   promoted cannot reserve, and large jobs wait out the threshold: promoted jobs start within an
   hour or two, so the large tail follows the threshold. Keeping reservations for medium and
   large jobs cut the large tail ratio from 2.49 to 1.24 (12 h) and 1.07 (8 h), and kept most of
   the medium gain.
3. **The small class's gain under SR came from the others not reserving.** Stopping only small
   jobs from reserving (W2-NS) left their tail at 0.93 of W2's; under SR-4 and SR-M4 it was 0.69
   and 0.45.
4. **Fewer jobs starve for long, more wait a while.** Under SR, medium jobs over 8 h fall from
   12–62 a seed to 0–2, while those over 4 h rise, as they wait for promotion.
5. **Age weights add little on this window.** W2 was better than B1 on one seed and worse on
   one; its score against B1 is 0.98.
6. **A class's tail is often one account.** `R-0405`'s small tail is mostly account035, whose
   small jobs fair share holds back. `R-0303`'s large tail is a handful of account021's 500 GB
   jobs, and the Jain failures there are account098.
7. **Tails are noisy where classes are small.** Seed 1's noise bands ran from 4% to 66%, and on
   `R-0303-s2` the large tail moved by a factor of 3 between two runs with the same inputs.

## 7. Limitations

**Boosts (Phases 4–5).**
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

**Selective reservations (Phase 6).** The simulator, trace and placement limits above apply
here too. Besides:
- **The hook was on in SR runs only** (R-I). W2 and B1 ran with it off. The rebuilt image was
  checked against the previous one with the hook off, but no run had the hook on and never
  promoted.
- **One test window, and one account in its small class.** account035 sends 47% of `R-0405`'s
  small jobs, so on seeds 1 and 3 the small tail mostly measures that account held back by fair
  share. `R-0123`, picked to avoid this, has no runs.
- **The variants and the 8 h threshold were chosen after the answer, on the same window.**
  Their results show where SR's loss came from; judging them needs a window they have not seen.
- **Thresholds:** medium's 4 h was never tuned. Large's 12 h overrode the tuning rule's pick of
  16 h on `R-0303`.
- **A small large class.** `R-0405` has 118–146 measured large jobs per seed, so the large tail
  is the mean of its 5 longest waits, and a few jobs of one account can set it (account013 on
  seed 3).
- **Noise bands from seed 1 only.** On `R-0303-s2` the large tail moved by a factor of 3 between
  two runs with the same inputs, far beyond seed 1's 7% band.
- **The bar was picked on two-day windows,** from three static settings that tied within noise.
- **Other mechanisms were not tried:** reservations by time waited (`bf_min_age_reserve`),
  partitions by size, and preemption. The simulator models neither requeue nor suspend.

## 8. Reproducing

From `ver_0.3/` with the pinned checkouts in `third_party/` and the trace in `dataset/`.

Common:

```
docker build -f sim/Dockerfile -t slurmsim:v03 .            # simulator image with the policy hook
.venv/bin/python -m sim.weights render                      # config/priority/ (B1, B1M, B1L, W1-W3)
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

Selective reservations (Phase 6; `config/evaluation_sr_initial.yaml`,
`config/evaluation_sr_tune.yaml`, `config/evaluation_sr_test_R0405.yaml`):

```
.venv/bin/python -m workloads.replay R-0303 R-0405 --seeds 1 2 3
.venv/bin/python -m sim.phase6_checks apply                 # and hookoff, sr, window
.venv/bin/python -m sim.batch --config config/evaluation_sr_initial.yaml --workloads all --with-repeats
.venv/bin/python -m evaluation.metrics --config config/evaluation_sr_initial.yaml --collect
.venv/bin/python -m evaluation.starvation                   # initial.json: W* and SR-4 against it
.venv/bin/python -m evaluation.figures_initial
.venv/bin/python -m sim.batch --config config/evaluation_sr_tune.yaml --workloads all \
    --policies SR-4L8,SR-4L12,SR-4L16 --parallel 9
.venv/bin/python -m evaluation.metrics --config config/evaluation_sr_tune.yaml --collect
.venv/bin/python -m evaluation.tune_sr                      # tune_large.json
.venv/bin/python -m sim.batch --config config/evaluation_sr_test_R0405.yaml --workloads all \
    --with-repeats --parallel 10
.venv/bin/python -m evaluation.metrics --config config/evaluation_sr_test_R0405.yaml --collect
.venv/bin/python -m evaluation.sr_tests                     # comparison.json: the answer
.venv/bin/python -m evaluation.figures_tests                # results/phase6/fig_*_test.png
```

Run sizes: a two-day `D` run takes 1–2.5 hours and up to 1.5 GB. A five-day `T` run takes
83–149 min and up to 2.0 GB. Twelve run at once. A two-day `R-0303` run takes 48–49 min and
up to 1.23 GB (16 at once); a week-long `R-0405` run takes 102–120 min and up to 2.0 GB (10 at
once).

## 9. Where things are

| What | File |
|---|---|
| Specification, plan, status, decisions and findings | `SPEC.md` (revised strategy: §9; tests: §10; selective reservations: §11), `PLAN.md`, `PROGRESS.md` |
| Setup metrics, choice of setting, spell analysis, figures, checks | `results/phase4/metrics.csv`, `selection.json`, `favored.json`, `fig_*.png`, `*_check.json` |
| Test metrics, answer, spell analysis, figures, checks | `results/phase5/metrics.csv`, `comparison.json`, `favored.json`, `fig_*.png`, `a4m_slice_check.json` |
| Phase 6: initial test, tuning, tests, figures, checks | `results/phase6/`: `metrics_initial.csv`, `initial.json`, `accounts_initial.json`, `promotions.json`; `metrics_tune.csv`, `tune_large.json`; `metrics_R0405.csv`, `accounts_R0405.csv`, `comparison.json`, `days_test.csv`, `accounts_test.json`, `promotions_test.json`; `fig_*.png`; `*_check.json` |
| Workload summaries | `results/workloads/` (`summary.csv`, `D_days.csv`, `D_bursts.csv`, `T_days.csv`, `T_bursts.csv`, `R_windows.csv`, `R_week_scan.csv`) |
| Run logs (every attempt) | `results/phase4/batches.jsonl`, `results/phase5/batches.jsonl`, `results/phase6/batches.jsonl` |
| Simulator notes and known issues | `sim/README.md` |

## 10. Glossary of codes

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
| `R-<MMDD>` | Phase 6 replay workloads on `htc32`: the trace in its own order, 1 job in 28, with a 12 h lead-in and a 24 h lead-out. Named by the first measured day. |
| `R-0303` | Sun 3 – Mon 4 March 2024, two measured days: the initial test. |
| `R-0405` | Fri 5 – Thu 11 April 2024, seven measured days: the tests. |
| `R-0123` | Tue 23 – Mon 29 January 2024: built as the test window, no runs. |

**Policies.**

| Code | Meaning |
|---|---|
| `B1` | Typical site setting: the example on Slurm's multifactor priority page, in which fair share dominates (10,000), and age and job size add 1,000 each. The baseline and the bar in Phases 4–5; in Phase 6, the baseline. |
| `B1M`, `B1L` | B1 plus a 5,000-point boost for **M**edium or **L**arge jobs: the states A4 switches into. |
| `A4` | When a class's waiting jobs have waited past a target, boost it for 60 minutes, return to B1, then hold B1 for a stabilization period. |
| `A4-<level>-<T>` | An A4 setting. Level `tight` (targets medium 2 h, large 6 h), `middle` (4 h / 12 h) or `loose` (8 h / 24 h); `T` is the stabilization period in minutes. A4-tight-120 is the setup's choice. |
| `A4M-tight-120` | A4-tight-120 with the large boost removed, so only medium is boosted. The policy under test. |
| `W1`–`W3` | Phase 6: B1 with stronger age weights, so that age closes the fair-share range after 24 h, 8 h or 2 h. |
| `W2`, `W*` | The bar of Phase 6: the best of W1–W3 in the initial test. |
| `SR-4` | Selective reservations: only jobs the controller promotes may hold a backfill reservation, and promoted jobs lead the queue. The first version promoted every class at 4 h. |
| `SR-4L12` | SR-4 as tested: medium jobs promoted at 4 h, large at 12 h, small never. `SR-4L8` and `SR-4L16` (large at 8 h and 16 h) were the other tuning candidates. |
| `SR-M4` | SR with only medium jobs promoted, at 4 h. |
| `-NS` | A variant in which small jobs never reserve and medium and large jobs reserve from submission: `W2-NS`, `SR-4L12-NS`, `SR-4L8-NS` (large promoted at 8 h). |

**Other codes.**

| Code | Meaning |
|---|---|
| `sm-`, `med-`, `lg-` with `short`, `med`, `long` | Phases 4–5: the 9 job classes. Size is the larger of a job's CPU and memory share of a node: small up to 1/16 (2 cores, 8 GB), medium up to 1/4 (8 cores, 32 GB), large above. Time limit: short up to 4 h, medium up to 24 h, long up to 7 days. `lg-long` is a large job with a limit over 24 h. |
| `armed`, `active`, `stabilizing` | A4's phases: waiting for a trigger; a 60-minute spell in B1M or B1L; the hold on B1 after it. |
| `T_stable` | The stabilization period after each spell, in minutes. |
| noise band | Phases 4–5: per pattern or kind, the larger relative range (max − min) / mean of mean wait over three runs of the same workload and policy. A difference inside it is not counted. |
| guards | Phases 4–5: per workload against B1: no size class's mean wait more than 25% higher, utilization at most 1 point lower, Jain's index over accounts at most 0.05 lower. |
| judged, calm | In the tests, a workload is judged when B1's matrix run has a mean wait of 30 min or more; below that it is calm, reported but not judged. |
| `w_c` | The median wait of class *c*'s waiting jobs: what the trigger compares with the target. |
| S-A … S-G, T-A … T-G | The design questions for the setup (SPEC §9.9) and the tests (SPEC §10.8), with their answers. |
| `htc32` | Phase 6's cluster: a 1/32 copy of the trace's htc nodes, 6 nodes of 64 cores and 2 of 112. |
| small, medium, large (Phase 6) | The three QOS on `htc32`: up to 4 cores and 17.75 GB; up to 16 cores and 71 GB; above. |
| tail wait, `S_c` | The mean wait of a size class's longest-waiting 1% of measured jobs, and at least 5 jobs: Phase 6's starvation measure. |
| promotion | Phase 6: the controller sets a starving job's priority to 1,000,000 plus its minutes waited, so it leads the queue and, under SR, may reserve. |
| better, worse, neither; partly | Phase 6's verdict on each seed against the bar (§5.5), and the answer when a policy is better on one or two seeds of three. |
| score (Phase 6) | The geometric mean, over the judged pairs of workload and class, of a policy's `S_c` divided by the reference's. Lower is better. |
| noise band, judged, guards (Phase 6) | Per class, the larger relative range of `S_c` over the three seed-1 runs of the bar and of the policy. A class is judged where the reference's tail wait is at least 2 h. Guards as in Phases 4–5, against the reference, except that a class's mean wait may rise by 10 minutes whatever the ratio (§5.5). |
| R-A … R-I | The design questions for Phase 6 (SPEC §11.11), with their answers. |
| matrix, repeat, repeat2, pilot | Run roles: a workload's main run under a policy; the two extra runs of the same, for the noise band; the first runs, made to check time and memory. |
