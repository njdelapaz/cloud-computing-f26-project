# REPORT — Adaptive Slurm priority weights (ver_0.3)

This report covers the experiment so far:
- the system built in Phases 1–2;
- the one-week evaluation that answered the research question of [SPEC.md](SPEC.md) §1
  (Phase 3);
- the revised strategy and its setup on two-day workloads (Phase 4);
- the design and progress of the five-day tests (Phase 5).

All paths are relative to `ver_0.3/`. The workload, policy and class codes are explained in
§9.

**Status, 2026-11-28.** Phases 1–4 are complete. In Phase 5, the test workloads and the
tested policy are built and checked, and the six pilot runs (task 5.4) passed. The other 24
runs are next. The test results, and so the answer for the revised strategy, are not in yet.

## Summary

> Can switching priority weights based on the live cluster state adapt to changing workloads
> and provide better overall service than a fixed weight setting: the neutral configuration
> (C0) or a typical site setting (B1)?

**Phase 3: switching among size preferences. The answer is no.** On 45 one-week simulations
(three scenarios × three seeds × five policies), none of the three adaptive policies beat the
neutral fixed setting C0:

| Mean wait (min), mean of 3 seeds | C0 neutral | B1 typical site | A1 | A2 | A3 |
|---|---|---|---|---|---|
| `N` ordinary week | **73** | 154 | 94 | 83 | 82 |
| `X` a different pattern each day | **321** | 547 | 412 | 417 | 597 |
| `Y` overlapping bursts | **33** | 139 | 55 | 60 | 189 |

- **The mechanism works.** The controller switches weights inside the running simulator, and
  every switch re-ranks the waiting queue within 2 simulated seconds.
- **Favoring a class shifts waiting onto the others.** About 90% of jobs are small, and C0
  already starts short jobs first, so delaying them costs more than favoring medium or large
  jobs gains. In 26 of 27 paired comparisons the adaptive policy had the longer mean wait.

**Phase 4: a revised strategy, set up on two-day workloads.** B1, the typical site setting,
is the baseline. When the jobs of one size class have waited past a target, that class gets
a 5,000-point boost for 60 minutes. Then the policy returns to B1 and holds it for a
stabilization period. The setup chose **A4-tight-120**: tight targets (medium 2 h, large
6 h) and 120 minutes of stabilization.
- **Mean wait:** 0.85 of B1's over the 12 setup workloads (0.78 on the seeds with a real
  queue). This is within the noise band (0.36). It beat B1 beyond noise on 3 workloads and
  lost beyond noise on none.
- **Medium boosts help the jobs they target.** Medium jobs waiting when a medium spell began
  waited 0.70 of their B1 waits.
- **Large boosts do not.** Large jobs waiting when a large spell began waited 1.27 of their
  B1 waits, and large jobs overall 1.33.
- **A spell rarely clears the backlog.** Under a standing queue the policy cycles every
  190 minutes.

**Phase 5: five-day tests (running).** The medium-only variant, **A4M-tight-120**, is tested
against plain B1 on nine five-day workloads from April to June, months the setup never saw.
That is 30 runs. It passes on a workload kind only if it beats B1 beyond noise on every
judged seed with the guards holding. The workloads are built, the policy passed its slice
check, and the six pilot runs passed.

## 1. What was built

| Part | What | Where |
|---|---|---|
| Cluster | 16 nodes × 32 cores × 128 GB, one partition, Slurm's backfill scheduler, priority recomputed every minute, in the UB Slurm Simulator (Slurm 23.11 with the simulator patches) | SPEC §2, `sim/` |
| Trace | Six months of a real site's job records, filtered to single-node CPU jobs; 8 data checks pass. Calibration week `K` (week 4) and evaluation week `N` (week 20) picked as the most typical weeks | SPEC §3, `workloads/trace.py`, `results/profile/` |
| Job classes | 9 classes: size small / medium / large (1/16 and 1/4 of a node) × time limit short / medium / long (4 h and 24 h) | SPEC §4, `config/classes.yaml` |
| Workloads | Cut from the trace and thinned to 95% of the cluster's memory. Phase 3: one-week `K`, `N`, `X` (a pattern a day), `Y` (bursts). Phase 4: two-day setup workloads `D`. Phase 5: five-day test workloads `T` | SPEC §3, §9.4, §10.2; `config/scenarios.yaml`; `workloads/build.py` |
| Fixed configurations | C0 neutral; C1–C3 favor large / small / medium via one QOS per size class; B1, SchedMD's multifactor example (fair share 10,000, age 1,000, job size 1,000); B1M and B1L, B1 plus a 5,000-point QOS boost for medium or large | SPEC §5, §8.2, §9.2; `config/weights.yaml`; `config/priority/` |
| Mechanism | A simulator patch adds a policy tick every 10 simulated minutes. Each tick writes a queue snapshot, runs the Python controller, and applies the chosen configuration in place. The simulator has no RPC thread, so an outside `scontrol` cannot do this | SPEC §7, `sim/patches/policy_hook.patch` |
| Policies | A1–A3 (Phase 3): switch among C0–C3 on the queue's or arrivals' class mix. A4 (Phase 4): boost spells on wait targets, with a return to B1 and a stabilization period. A4M (Phase 5): A4 with medium only | SPEC §6, §8.2, §9.3, §10.3; `controller/policy.py` |

**Checked along the way (Phases 1–2):**
- **Configurations:** in the simulator, the favored class came first in 100% of cross-class
  pairs, and weights and QOS factors matched in all five check runs.
- **Mechanism:** every switch re-ranked all waiting jobs within 2 simulated seconds. A
  missing configuration was rejected, and a failing controller changed nothing.
- **Adaptive week on `K`:** 1,981 ticks logged by both the simulator and the controller,
  49 of 49 switches applied, and replay of the controller's decisions exact.

## 2. Phase 3: switching among size preferences (one-week evaluation)

### 2.1 How it was evaluated

The adaptive policies:
- **A1:** a class is favored when its share of the waiting queue is unusual for `K`. It
  enters at the class's 80th percentile and leaves below the 60th, with a 60-minute minimum
  stay.
- **A2:** A1 with 120-minute stays in the small and medium states.
- **A3:** the same trigger on arrivals in the last hour instead of the waiting queue.

All three start in C0, and every parameter was fixed on `K` before evaluation.

- **Runs.** 5 policies × 9 workloads (`N`, `X`, `Y` × seeds 1–3) = 45 one-week runs. Each run
  continues until the queue has drained. C0 and A1 ran three times on seed 1 of each scenario
  for the noise band: 12 more runs.
- **Checks.** Every run passed `sim/check_run.py`: each job ran exactly once with its own CPUs,
  memory, limit, user, account and QOS, and for its trace run time. Adaptive runs also passed
  `controller/summarize.py`: every tick logged on both sides, every switch applied, replay
  exact.
- **Primary metric:** mean wait. Also measured: median and 95th-percentile wait, bounded
  slowdown, wait by size class and job class, utilization, node imbalance, and Jain's fairness
  index over accounts (SPEC §8.5).
- **The bar, `S*`:** the better of C0 and B1 averaged over the nine workloads. It is C0, at
  142 min against B1's 280.
- **Effective.** An adaptive policy is effective on a scenario only if, on all three seeds:
  - it beats `S*` by more than the noise band; and
  - no size class waits more than 25% longer, utilization drops by no more than 1 point, and
    Jain's index drops by no more than 0.05.
- **Answer rule:** yes if effective on both `X` and `Y` and no worse on `N`; partly if
  effective on one of them; no otherwise (SPEC §8.6).

### 2.2 Results

![Mean wait by policy](results/phase3/fig_mean_wait.png)

| Mean wait (min) | C0 | B1 | A1 | A2 | A3 |
|---|---|---|---|---|---|
| N-s1 | **75** | 221 | 111 | 88 | 95 |
| N-s2 | 50 | 62 | 60 | 54 | **37** |
| N-s3 | **96** | 178 | 110 | 105 | 113 |
| X-s1 | **333** | 686 | 357 | 374 | 356 |
| X-s2 | 269 | **54** | 490 | 320 | 548 |
| X-s3 | **359** | 902 | 390 | 556 | 886 |
| Y-s1 | **35** | 153 | 44 | 74 | 224 |
| Y-s2 | **27** | 110 | 53 | 53 | 271 |
| Y-s3 | **37** | 155 | 68 | 53 | 73 |

**Noise.** Three runs of the same workload and policy differ by up to 22% on `N`, 31% on `X`
and 24% on `Y` (relative range of mean wait over the C0 and A1 repeat sets).

![Mean wait by size class](results/phase3/fig_class_waits.png)

| Mean of 3 seeds | C0 | B1 | A1 | A2 | A3 |
|---|---|---|---|---|---|
| `N` small (min) | **25** | 129 | 63 | 57 | 55 |
| `N` medium (h) | 6.7 | **0.7** | 4.3 | 3.0 | 1.6 |
| `N` large (h) | 19.5 | 25.8 | 15.4 | **15.0** | 20.0 |
| `X` small (min) | **304** | 523 | 386 | 401 | 600 |
| `X` medium (h) | 11.2 | 18.7 | 13.9 | 11.3 | **9.6** |
| `X` large (h) | 6.1 | 6.6 | 17.2 | 12.2 | **5.7** |
| `Y` small (min) | **21** | 132 | 47 | 53 | 198 |
| `Y` medium (h) | 2.3 | 3.7 | 1.8 | **1.7** | 1.9 |
| `Y` large (h) | 2.3 | **2.0** | 3.2 | 3.4 | 2.0 |

On `N` the adaptive policies cut medium and large waits, but small jobs wait more than twice
as long. Small jobs are 89–95% of the jobs in every workload, so the mean follows them.

| Mean of 3 seeds | C0 | B1 | A1 | A2 | A3 |
|---|---|---|---|---|---|
| `N` 95th-pct wait (h) | **5.7** | 8.9 | 8.3 | 6.9 | 7.0 |
| `N` bounded slowdown | 3.94 | **3.00** | 3.85 | 3.15 | 3.35 |
| `N` Jain's index | 0.12 | **0.51** | 0.18 | 0.20 | 0.28 |
| `X` 95th-pct wait (h) | **22.3** | 75.4 | 23.8 | 24.3 | 32.2 |
| `X` bounded slowdown | **26.7** | 26.9 | 32.4 | 33.6 | 45.3 |
| `X` Jain's index | 0.23 | 0.15 | 0.28 | 0.29 | **0.41** |
| `Y` 95th-pct wait (h) | **2.8** | 18.3 | 4.4 | 4.9 | 13.6 |
| `Y` bounded slowdown | **2.37** | 6.57 | 4.13 | 4.64 | 13.22 |
| `Y` Jain's index | 0.26 | 0.20 | 0.35 | 0.40 | **0.44** |
| Utilization `N` / `X` / `Y` | 0.76 / 0.64 / 0.71 | 0.77 / 0.59 / 0.69 | 0.75 / 0.57 / 0.70 | 0.75 / 0.57 / 0.71 | 0.75 / 0.59 / 0.68 |

- **Bounded slowdown on `N`,** which counts each wait against the job's run time, favors A2,
  A3 and B1 over C0. On `X` and `Y` C0 leads on both measures, so the answer is no either way.
- **Fairness:** the adaptive policies spread service across accounts more evenly than C0.
- **Utilization and node imbalance** barely move. Priority changes which job starts, not
  where (SPEC §1).

**The verdict** (`results/phase3/comparison.json`, 27 paired comparisons with `S*` = C0):
- 26 have a longer mean wait than C0, 15 of them by more than the noise band;
- the one shorter wait, A3 on `N-s2` (−25%, beyond the band), more than doubles small jobs'
  waits;
- the small-job guard fails in 22 of 27, utilization in 13, fairness in none.

No variant is effective on `N`, `X` or `Y`, so the answer is **no**.

### 2.3 What the adaptive policies did

| Submission week, mean of 3 seeds | A1 | A2 | A3 |
|---|---|---|---|
| Switches a day `N` / `X` / `Y` | 5.4 / 2.6 / 6.0 | 5.0 / 2.7 / 4.9 | 7.8 / 1.7 / 2.7 |
| Reversals within 2 h a week, `N` / `X` / `Y` | 12.3 / 3.3 / 13.7 | 4.3 / 1.7 / 7.0 | 10.7 / 4.0 / 5.3 |
| Time favoring large, `N` / `X` / `Y` | 39 / 6 / 36% | 41 / 8 / 17% | 20 / 30 / 61% |

- **A2's longer stays** cut quick reversals by about two thirds on `N`, but did not shorten
  waits.
- **A3's arrivals signal** reacts to one or two large arrivals an hour, so A3 spent 61% of
  the `Y` week favoring large.
- **On `X`,** the adaptive policies help only on the days built for a size preference: the
  large-long day and the memory-heavy medium day.

![X: mean wait by day](results/phase3/fig_x_days.png)

**While a class is favored** (`evaluation/favored.py`; jobs whose wait was mostly in their own
class's state, against the same jobs under C0):

| Change in mean wait vs C0, favored jobs (A1 / A2 / A3) | `N` | `X` | `Y` |
|---|---|---|---|
| medium, while medium is favored | −55 / −65 / −91% | +5 / −11 / −32% | −79 / −80 / −84% |
| large, while large is favored | −33 / −30 / −83% | +57 / +15 / −51% | −1 / −4 / −30% |
| small, while small is favored | +103 / +49 / +26% | +17 / +25 / +31% | +113 / +145 / +368% |

The other jobs usually paid more than the favored jobs gained. On `N`, A1's large spells
saved large jobs about 4,300 job-hours and cost the others 11,500. Phase 4 later found that
choosing jobs by how much of their wait fell in a state flatters that state (§3.5). These
figures overstate the favored classes' gains, and may understate small jobs' losses.

**A fixed favor-small setting did better.** C2, run fixed, beat C0 on all three `N` seeds
(mean 48 against 73 min). It was outside the verdict, which compared only C0 and B1 as fixed
settings.

### 2.4 Why switching did not pay

1. **The majority sets the mean.** Small jobs are about 90% of the jobs. Any state other than
   small or mix delays them.
2. **C0 already serves short jobs first.** Most small jobs have short limits, so a dedicated
   small state adds little.
3. **The waiting-queue signal answers back.** Favoring a class empties it from the queue,
   the state ends, and the next state is often small, catching up on the backlog that built
   up meanwhile.
4. **Arrivals are noisy for rare classes.** A3 favored large far more than large jobs' share
   of the load justifies.
5. **Load balance cannot move.** Node imbalance is the same under every policy.

## 3. Phase 4: B1 baseline with boost spells and a stabilization period

### 3.1 Why a revised strategy

Phase 3 showed three things the revised strategy builds on:
- favoring small never helped small jobs, so there is no small state;
- favoring medium or large did help those jobs while it lasted;
- the states chained into each other through the backlogs they left.

So in the revised strategy, each spell is short and fixed, followed by a return to the
baseline and a period in which the policy does not react (SPEC §9.1). The decisions on the
design (S-A to S-G) are in SPEC §9.9.

### 3.2 Design

| Part | Setting |
|---|---|
| Baseline | B1, the typical site setting, and the bar (S-A). C0 is not run. |
| Boost states | B1M and B1L: B1 plus `PriorityWeightQOS = 5000`, with only the favored class's QOS raised. 5,000 points is about three typical fair-share gaps under B1 (S-C). Check: the favored job came first in 95.7% of cross-class pairs, and in every pair whose B1 gap was under 5,000. |
| Trigger | Every 10 minutes, the median wait of each class's waiting jobs is compared with its target (S-B). A class qualifies at or above its target, if it is at least 10% of the waiting jobs and at least 20 jobs wait (S-G). Two ticks in a row start a spell. |
| Target levels | tight: medium 2 h, large 6 h; middle: 4 h / 12 h; loose: 8 h / 24 h |
| Cycle | `armed` → favor the class for 60 minutes → return to B1 → `stabilizing` for `T_stable` (the queue is not read) → `armed`. `T_stable` ∈ {0, 30, 60, 120, 240, 480} min (S-E). |

### 3.3 Setup workloads (`D`)

| Item | Setting |
|---|---|
| Source | Trace weeks 1–12 (January to March), without the maintenance week; tests use other months (S-F) |
| Frame | A warm start: at time 0, the running set of a busy cluster at 95% of memory (232–287 jobs). Then a 12 h natural lead-in, two measured days from Monday midnight, and a 24 h natural lead-out (S-D) |
| Patterns | `nat` (natural), `acct` (one account supplies half the load), `alt` (6 h blocks alternating a small-job flood and large jobs on a 60% natural base), `over` (24 bursts of 1–3 h, one size class each, on a 60% base) |
| Size | 4 patterns × 3 seeds = 12 workloads, 6.9k–24.3k measured jobs |

Three more patterns were built and then dropped on request:
- a large-long heavy pattern (180 measured jobs, the noisiest);
- a small-job flood, which cannot trigger the policy;
- memory-heavy medium jobs, where a medium boost has nothing to move them ahead of.

### 3.4 How the setting was chosen

Two stages, each scored on all 12 workloads (SPEC §9.5–9.6):
- **Score:** each setting's mean wait divided by B1's on the same workload, averaged
  geometrically over the 12.
- **Noise band:** B1 and A4-middle-60 ran three times on seed 1 of each pattern. The bands
  were nat 0.69, acct 0.28, alt 0.23 and over 0.22, a mean of 0.36.
- **Rule, fixed before the runs:**
  - the lowest score wins;
  - settings within the noise band of the lowest tie;
  - ties go to the fewest guard failures, then the looser level or longer period.

All 124 runs passed their checks at the first attempt: stage 1 had 48 runs plus 16 repeats,
stage 2 had 60.

**Stage 1: target level, at `T_stable` = 60 min.**

| Level | Score | Beats B1 beyond noise | Spells per day, medium / large | Time favored | Guard failures (of 60) |
|---|---|---|---|---|---|
| tight | **0.87** | better on 2, worse on 0 | 2.2–5.8 / 1.0–1.8 | 17–30% | 18 |
| middle | 1.02 | better on 1, worse on 1 | 1.8–5.7 / 0–0.5 | 9–24% | 18 |
| loose | 1.07 | better on 0, worse on 1 | 0.5–3.8 / 0 | 2–15% | 13 |

All three tied within the band, and the rule picked loose on guard failures. **Tight was
chosen instead, on request.** It has the lowest score and the only wins beyond noise. Loose
fires about twice a day and never for large, so stage 2's periods would barely have differed.

**Stage 2: `T_stable`, at the tight level.**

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

The grouping of SPEC §9.6 and Phase 3, jobs whose wait was *mostly* inside a spell, selects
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

On these workloads, the revised strategy does what it was designed to do for medium jobs, at
a modest cost to other jobs. Over all jobs it is ahead of B1, but not beyond noise. Large
boosts hurt the jobs they aim at. This is a setup result, tuned on these workloads; Phase 5
judges it.

## 4. Phase 5: five-day tests (in progress)

### 4.1 Design

SPEC §10 sets the design. It was approved on 2026-11-28 with two choices by request: test
only the medium-only variant (T-A), and use plain B1 as the bar (T-B).

| Item | Setting |
|---|---|
| Question | Does the setup's choice beat B1 beyond noise on new months? Do the medium jobs it targets wait less? What do large jobs pay? |
| Workloads | `T-nat` (five natural days), `T-shift` (one pattern a day: nat, acct, alt, over, nat) and `T-over` (60 bursts over five days) × seeds 1–3, from weeks 13–23 (April to June) without `N`. Warm start, 12 h lead-in, five measured days (Monday to Friday), 24 h lead-out |
| Policies | B1, the bar, without the policy hook; A4M-tight-120, the setup's choice with the large state removed |
| Runs | 2 policies × 9 workloads + 12 repeats (both policies, three runs on seed 1 of each kind) = 30 |
| Pass rule | Effective on a kind if, on every judged seed (at least two), mean wait is below B1's by more than the noise band and the guards hold (no class +25%, utilization −1 point, Jain −0.05). A workload where B1's mean wait is under 30 minutes is reported but not judged. Yes / partly / no as in Phase 3, with `T-shift` and `T-over` in place of `X` and `Y` |
| Also reported | Per-kind geometric-mean ratio, the targeted jobs, large jobs' waits |

### 4.2 Progress

| Task | Status | Result |
|---|---|---|
| 5.1 Spec | done | SPEC §10, PLAN 5.2–5.7 |
| 5.2 Test workloads | done | 9 workloads. Measured jobs: `T-nat` 16.2k–19.4k, `T-shift` 32.8k–36.7k (over half on its flood day), `T-over` 15.6k–19.4k. Measured memory load 0.89–0.95. D workloads still rebuild byte-identically. |
| 5.3 Medium-only policy | done | `config/evaluation_test.yaml`. Slice check, first 36 h of `T-shift-s1`: 1,117 ticks on both sides, 4 switches applied, replay exact, only medium spells (2). |
| 5.4 Pilot | done | B1 and A4M on `T-shift-s1` with their repeats (6 runs, at once): all passed; 100–114 min, under 1.9 GB and half a core each. Batch size twelve. One-workload noise band 0.43 |
| 5.5 Test runs | pending | the other 24 runs |
| 5.6 Analysis | pending | the answer by SPEC §10.6, targeted jobs, figures |
| 5.7 Report | pending | this report, completed with the test results |

**What to expect.** In the setup, the chosen setting beat B1 beyond noise on 3 of 12
workloads. Large jobs waited ×1.33, which would fail the large-class guard. Removing the
large state does not remove that cost, since medium spells push large jobs back too. A "no"
or "partly" under the strict rule is likely and would be a valid result. The targeted-job
and large-job figures will show what the policy does either way.

## 5. What has been learned so far

1. **The mean is set by the majority.** Small jobs are about 90% of the jobs, so anything that
   delays them dominates, whatever it does for medium and large jobs (Phases 3 and 4).
2. **Boosting medium jobs works for them.** Phase 3 suggested it, and Phase 4's fairer
   measure confirms it: medium jobs already waiting when a medium spell began waited 0.58–0.91
   of their B1 waits at every setting. With a short, fixed spell and B1 underneath, the cost
   to other jobs is small (×1.05 at the chosen setting).
3. **Boosting large jobs does not.** A short boost seldom gets a large job started. Under B1,
   large jobs lose more to the medium spells than they gain from their own.
4. **Short spells do not clear backlogs.** The trigger is usually still holding when the
   stabilization period ends, so the policy cycles rather than corrects.
5. **Measuring the effect needs care.** Run-to-run noise is 0.22–0.69 of the mean wait on
   two-day workloads. Calm workloads turn minutes into large ratios. And picking the jobs by
   how much of their wait fell in a spell flatters the spell: it puts medium jobs at ×0.07 of
   their B1 waits, where the jobs waiting when the spell began show ×0.70.

## 6. Limitations

- **Simulator noise.** Repeats of the same run differ by up to 22–31% on one-week workloads
  and 22–69% on two-day ones. Paired comparisons and noise bands account for it, but a single
  run per seed still carries it.
- **Known simulator issues,** reported per run and allowed by the checks: completions and
  submissions a few seconds late at busy instants, and rare lost finish events or early
  finishes (Phase 3 over 57 runs: 163 lost finish events, 2 early finishes; `sim/README.md`).
- **The policy hook was not controlled.** B1 runs without the hook and every adaptive run
  with it, ticking every 10 minutes. Only the hook switched off was checked against the
  unpatched simulator. In the setup's repeats there is no sign it raises waits. Phase 5 keeps
  plain B1 as the bar by request, so this stays unmeasured.
- **Two setup choices overrode the fixed rule.** Tight over loose, and 120 over 240 min. In
  both cases every setting was within the noise band, and the rule's tie-break turned on
  guard failures, which were mostly noise. Both overrides are recorded next to the rule's
  pick in `results/phase4/selection.json`. Phase 5 tests the result on new months.
- **Setup tuned on 12 workloads,** one of whose three seeds had little queue.
- **One trace, thinned.** All workloads come from one site's six months, keeping a few percent
  of its jobs, so accounts have few jobs each. Fair share under B1 has little history in a
  run of a few days; the warm start and lead-in help only partly.
- **Placement fixed, single-node jobs only,** by design (SPEC §1).
- **Comparators.** Phase 3 compared only C0 and B1 as fixed settings; a fixed favor-small
  setting did better on `N`. Phases 4–5 compare against B1 only, and C0 is not run.
- **No scale-up.** The four-week run of Phase 3 was skipped after the one-week answer was a
  clear no.

## 7. Reproducing

From `ver_0.3/` with the pinned checkouts in `third_party/` and the trace in `dataset/`.

Phases 1–3:

```
docker build -f sim/Dockerfile -t slurmsim:v03 .            # simulator image with the policy hook
.venv/bin/python -m workloads.build K N X Y --seeds 1 2 3   # workloads/traces/
.venv/bin/python -m sim.weights render                      # config/priority/
.venv/bin/python -m sim.batch --workloads all               # 45 matrix runs (config/evaluation.yaml)
.venv/bin/python -m sim.batch --workloads N-s1 X-s1 Y-s1 --policies C0,A1 --role pilot
.venv/bin/python -m sim.batch --workloads N-s1 X-s1 Y-s1 --policies C0,A1 --role repeat
.venv/bin/python -m evaluation.metrics --collect            # results/phase3/metrics.csv
.venv/bin/python -m evaluation.compare                      # results/phase3/comparison.json
.venv/bin/python -m evaluation.figures                      # results/phase3/fig_*.png
.venv/bin/python -m evaluation.favored                      # results/phase3/favored.json
```

Phase 4 (setup; `config/evaluation_setup.yaml`):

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

Phase 5 (tests; `config/evaluation_test.yaml`):

```
.venv/bin/python -m workloads.build T --seeds 1 2 3
.venv/bin/python -m sim.phase5_checks --hours 36            # A4M slice check
.venv/bin/python -m sim.batch --config config/evaluation_test.yaml --workloads all --with-repeats --parallel 12
```

Run sizes: a one-week `X` run takes about 3 hours and 4 GB. A two-day `D` run takes 1–2.5
hours and up to 1.5 GB, and twelve ran at once. A five-day `T-shift` run takes 100–114 min and
under 1.9 GB; twelve run at once.

## 8. Where things are

| What | File |
|---|---|
| Specification, plan, status, decisions and findings | `SPEC.md` (Phase 4: §9; Phase 5: §10), `PLAN.md`, `PROGRESS.md` |
| Phase 3 metrics, comparison, favored-class analysis, figures | `results/phase3/` |
| Phase 4 metrics, choice of setting, spell analysis, figures, checks | `results/phase4/metrics.csv`, `selection.json`, `favored.json`, `fig_*.png`, `*_check.json` |
| Phase 5 checks and runs | `results/phase5/` |
| Workload summaries | `results/workloads/` (`summary.csv`, `D_days.csv`, `D_bursts.csv`, `T_days.csv`, `T_bursts.csv`) |
| Run logs (every attempt) | `results/phase3/batches.jsonl`, `results/phase4/batches.jsonl`, `results/phase5/batches.jsonl` |
| Phase 2 results (mechanism, adaptive `K` week) | `results/phase2/` |
| Simulator notes and known issues | `sim/README.md` |

## 9. Glossary of codes

**Workloads.** A workload is named `<scenario>-s<seed>`. Each seed draws different jobs from
the same pool, so `N-s2` is the second version of `N`.

| Code | Meaning | Used in |
|---|---|---|
| `K` | Calibration week: a typical real week (week 4, from January 29). Everything tuned in Phases 1–3 was tuned on it. | Phases 1–3 |
| `N` | Natural week: the most typical real week (week 20, May 20–26), thinned to load. | Phase 3 |
| `X` | Shifting week: one pattern a day (natural, small-job flood, large-long jobs, one account, memory-heavy medium, natural, alternating bursts). | Phase 3 |
| `Y` | Overlapping bursts: a natural background at 60% of load, plus 22 bursts of `X`'s patterns at random times. | Phase 3 |
| `M` | Multi-week scale-up: planned four-week runs, skipped. | — |
| `D` | Setup workloads: a warm start, a 12 h lead-in, two measured days and a 24 h lead-out, from weeks 1–12. | Phase 4 |
| `T` | Test workloads: the same frame with five measured days, from weeks 13–23. | Phase 5 |

**Patterns and kinds** in `D` and `T` names, as in `D-alt-s1` or `T-shift-s2`:

| Code | Meaning |
|---|---|
| `nat` | Natural traffic: real jobs, keeping their time of day. |
| `acct` | One account, the pool's top account, supplies half the load. |
| `alt` | Alternating blocks: 6 h blocks alternate a small-job flood and large jobs, on a 60% natural base. |
| `over` | Overlapping bursts: 1–3 h bursts of one size class each (small, medium, large in turn), on a 60% natural base. |
| `shift` | `T` only: one pattern a day: nat, acct, alt, over, nat. |
| `flood`, `lglong`, `mem` | A small-job flood, large-long jobs, and memory-heavy medium jobs. Built for `D` but not evaluated (§3.3). |

**Policies.** The letters group them: **B** for baseline settings, **C** for the fixed size
configurations, **A** for adaptive policies that switch while running.

| Code | Meaning |
|---|---|
| `B0` | FIFO: all weights 0, Slurm's default. Dropped before the Phase 3 comparison. |
| `B1` | Typical site setting: SchedMD's multifactor example, in which fair share dominates (10,000), and age and job size add 1,000 each. The bar in Phases 4–5. |
| `B1M`, `B1L` | B1 plus a 5,000-point boost for **M**edium or **L**arge jobs: the states A4 switches into. |
| `C0` | Neutral: no size preference; shortest time limit first, then fair share. The best fixed setting in Phase 3. |
| `C1`, `C2`, `C3` | A size preference ahead of C0's ordering. C1 favors large, then medium, then small; C2 small, then medium, then large; C3 medium, with small and large equal. The states A1–A3 switch among. |
| `A1` | Phase 3: favors a class when its share of the waiting queue is unusually high for `K`, staying at least 60 minutes. |
| `A2` | A1 with 120-minute minimum stays in the small and medium states. |
| `A3` | A1's trigger on arrivals in the last hour instead of the waiting queue. |
| `A4` | Phase 4: when a class's waiting jobs have waited past a target, boost it for 60 minutes, return to B1, then hold B1 for a stabilization period. |
| `A4-<level>-<T>` | An A4 setting. Level `tight` (targets medium 2 h, large 6 h), `middle` (4 h / 12 h) or `loose` (8 h / 24 h); `T` is the stabilization period in minutes. A4-tight-120 is the setup's choice. |
| `A4M-tight-120` | A4-tight-120 with the large boost removed, so only medium is boosted. The policy under test in Phase 5. |
| `S*` | Phase 3's bar: the better of C0 and B1 over the nine workloads. It was C0. |

**Other codes.**

| Code | Meaning |
|---|---|
| `sm-`, `med-`, `lg-` with `short`, `med`, `long` | The 9 job classes. Size is the larger of a job's CPU and memory share of a node: small up to 1/16 (2 cores, 8 GB), medium up to 1/4 (8 cores, 32 GB), large above. Time limit: short up to 4 h, medium up to 24 h, long up to 7 days. `lg-long` is a large job with a limit over 24 h. |
| `T_stable` | The stabilization period after each A4 spell, in minutes. |
| `w_c` | The median wait of class *c*'s waiting jobs: what A4's trigger compares with the target. |
| S-A … S-G, T-A … T-G | The design questions for Phase 4 (SPEC §9.9) and Phase 5 (SPEC §10.8), with their answers. |
| matrix, repeat, pilot | Run roles: a workload's main run under a policy; an extra run of the same, for the noise band; one of the first runs, made to check time and memory. |
