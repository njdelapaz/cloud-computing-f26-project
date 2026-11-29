# REPORT — Adaptive Slurm priority weights (ver_0.3)

This report covers the revised strategy: short priority boosts on top of a typical site
setting, B1. It has two parts:
- the setup on two-day workloads, which chose the setting (Phase 4);
- the five-day tests of that setting on months the setup never saw (Phase 5).

The workloads and experiments of the earlier design are left out. §1 describes the parts of
the system the revised strategy still uses. All paths are relative to `ver_0.3/`, and the
codes are explained in §9.

**Status, 2026-11-29.** The setup is complete. The tests are run and analysed, and the
answer is **no** (SPEC §10.6). This report gets the full test results in task 5.7.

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
  everywhere else.
- **Medium jobs gained more than in the setup, the others paid more.** Medium jobs waiting
  when a medium spell began waited ×0.48 of their B1 waits; the other jobs waiting then
  waited ×1.30, losing more job-hours than the medium jobs saved.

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
| Question | Does the setup's choice beat B1 beyond noise on new months? Do the medium jobs it targets wait less? What do large jobs pay? |
| Workloads | `T-nat` (five natural days), `T-shift` (one pattern a day: nat, acct, alt, over, nat) and `T-over` (60 bursts over five days) × seeds 1–3, from weeks 13–19 and 21–23 (April to June). Warm start, 12 h lead-in, five measured days (Monday to Friday), 24 h lead-out. Measured jobs: `T-nat` 16.2k–19.4k, `T-shift` 32.8k–36.7k (over half on its flood day), `T-over` 15.6k–19.4k |
| Policies | B1, the bar, without the policy hook; A4M-tight-120, the setup's choice with the large state removed |
| Runs | 2 policies × 9 workloads + 12 repeats (both policies, three runs on seed 1 of each kind) = 30; after the pilot, twelve at a time |
| Noise band | Per kind, the larger relative range of mean wait over the three seed-1 runs of B1 and of A4M |
| Pass rule | Effective on a kind if, on every judged seed (at least two), mean wait is below B1's by more than the noise band and the guards of §3.2 hold. A workload where B1's mean wait is under 30 minutes is reported but not judged (T-E) |
| Answer | **Yes:** effective on `T-shift` and `T-over`, and on `T-nat` within the noise band of B1 or better. **Partly:** effective on only one of `T-shift` and `T-over`, or on both but worse than B1 on `T-nat`. **No:** otherwise |
| Also reported | Per-kind geometric-mean ratio, the targeted jobs, large jobs' waits, each `T-shift` day on its own |

### 4.2 Progress

| Task | Status | Result |
|---|---|---|
| 5.1 Spec | done | SPEC §10, PLAN 5.2–5.7 |
| 5.2 Test workloads | done | 9 workloads, measured memory load 0.89–0.95. The `D` workloads still rebuild byte-identically. |
| 5.3 Medium-only policy | done | `config/evaluation_test.yaml`. Slice check passed (§1). |
| 5.4 Pilot | done | B1 and A4M on `T-shift-s1` with their repeats (6 runs, at once): all passed; 100–114 min, under 1.9 GB and half a core each. Batch size twelve. |
| 5.5 Test runs | done | All 30 passed at the first attempt (`results/phase5/metrics.csv`). `T-nat` 83–95 min, `T-over` 87–103 min, `T-shift` 100–149 min each. Every A4M run had only medium spells (6–20 each). |
| 5.6 Analysis | done | Answer **no**: effective on neither `T-shift` nor `T-over`; `T-nat` not judged (one judged seed). Medium jobs waiting when a spell began ×0.48 of their B1 waits, the other jobs ×1.30 (SPEC §10.6, `results/phase5/`) |
| 5.7 Report | pending | this report, completed with the test results |

### 4.3 First look: the pilot workload

Only `T-shift-s1`, before the analysis of task 5.6:

| `T-shift-s1`, three runs each | B1 | A4M-tight-120 |
|---|---|---|
| Mean wait (min) | 45–53 | 41–65 |
| Relative range | 0.17 | 0.43 |
| Medium jobs' mean wait (min) | 95–118 | 41–64 |
| Medium spells | — | 8, 12, 13 |

- **Noise is wide on this kind.** The noise band for `T-shift` is 0.43, so A4M must cut mean
  wait by more than 43% on each judged seed to count as effective there. The spread comes
  from single days: across A4M's three runs, mean wait on the one-account day ranged from 20
  to 186 min, and on the last day from 33 to 143 min.
- **Medium jobs gain, as in the setup.** They waited about half as long as under B1.
- **Small jobs pay on the main pair.** In the matrix runs, small jobs waited 62 min under A4M
  against 45 under B1. That is more than 25% higher, so this pair fails a guard, and overall
  mean wait is 60 min against 47.

**What to expect.** In the setup, the chosen setting beat B1 beyond noise on 3 of 12
workloads. Large jobs waited ×1.33, which would fail the large-class guard. Removing the
large state does not remove that cost, since medium spells push large jobs back too. A "no"
or "partly" under the strict rule is likely and would be a valid result. The targeted-job
and large-job figures will show what the policy does either way.

## 5. What has been learned so far

1. **The mean is set by the majority.** Small jobs are 71–91% of the jobs, so anything that
   delays them outweighs what it does for medium and large jobs. Among the stabilization
   periods, the best score went with the only clear gain for small jobs (×0.86 at 120 min).
2. **Boosting medium jobs works for them.** Medium jobs already waiting when a medium spell
   began waited 0.58–0.91 of their B1 waits at every setting. With a short, fixed spell and B1
   underneath, the cost to other jobs is small (×1.05 at the chosen setting).
3. **Boosting large jobs does not.** A short boost seldom gets a large job started. Under B1,
   large jobs lose more to the medium spells than they gain from their own.
4. **Short spells do not clear backlogs.** The trigger is usually still holding when the
   stabilization period ends, so the policy cycles rather than corrects.
5. **Measuring the effect needs care.** Run-to-run noise is 0.22–0.69 of the mean wait on
   two-day workloads, and 0.43 on the pilot's five-day workload. Calm workloads
   turn minutes into large ratios. And picking the jobs by how much of their wait fell in a
   spell flatters the spell: it puts medium jobs at ×0.07 of their B1 waits, where the jobs
   waiting when the spell began show ×0.70.

## 6. Limitations

- **Simulator noise.** Repeats of the same run differ by 22–69% on two-day workloads and by
  43% on the pilot's five-day workload. Paired comparisons and noise bands account for it, but a
  single run per seed still carries it.
- **Known simulator issues,** reported per run and allowed by the checks: completions and
  submissions a few seconds late at busy instants, and rare lost finish events or early
  finishes (`sim/README.md`).
- **The policy hook was not controlled.** B1 runs without the hook and every adaptive run
  with it, ticking every 10 minutes. Only the hook switched off was checked against the
  unpatched simulator. In the setup's repeats there is no sign it raises waits. The tests keep
  plain B1 as the bar by request, so this stays unmeasured.
- **Two setup choices overrode the fixed rule.** Tight over loose, and 120 over 240 min. In
  both cases every setting was within the noise band, and the rule's tie-break turned on
  guard failures, which were mostly noise. Both overrides are recorded next to the rule's
  pick in `results/phase4/selection.json`. The tests check the result on new months.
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
```

Run sizes: a two-day `D` run takes 1–2.5 hours and up to 1.5 GB. A five-day `T` run takes
83–149 min and up to 2.0 GB. Twelve run at once.

## 8. Where things are

| What | File |
|---|---|
| Specification, plan, status, decisions and findings | `SPEC.md` (revised strategy: §9; tests: §10), `PLAN.md`, `PROGRESS.md` |
| Setup metrics, choice of setting, spell analysis, figures, checks | `results/phase4/metrics.csv`, `selection.json`, `favored.json`, `fig_*.png`, `*_check.json` |
| Test checks and runs | `results/phase5/` |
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
| `w_c` | The median wait of class *c*'s waiting jobs: what the trigger compares with the target. |
| S-A … S-G, T-A … T-G | The design questions for the setup (SPEC §9.9) and the tests (SPEC §10.8), with their answers. |
| matrix, repeat, repeat2, pilot | Run roles: a workload's main run under a policy; the two extra runs of the same, for the noise band; the first runs, made to check time and memory. |
