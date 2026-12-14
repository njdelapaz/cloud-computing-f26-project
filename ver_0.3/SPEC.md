# SPEC — Adaptive Slurm Priority Weights (ver_0.3)

This document specifies Steps 1–6 of the `Project` brief in this folder:
- workloads, job classification and priority configurations (Steps 1–3, built in Phase 1);
- the cluster states that trigger a change and the mechanism that applies it (Steps 4–5,
  built in Phase 2);
- simulation of the full setup and its evaluation (Step 6, §8, approved for Phase 3);
- a revised strategy after the Phase 3 answer: B1 as the baseline, two favored states, and a
  stabilization period after each favored spell, set up on two-day workloads (§9, approved
  for Phase 4);
- five-day tests of the setup's choice on workloads from other months (§10, Phase 5);
- selective reservations against starvation in each size class, against wait-time weights, on
  a new cluster and replay workloads (§11, Phase 6).

[PLAN.md](PLAN.md) lays out the order of work.

**Scope rule (from the brief):** everything lives in and refers only to `ver_0.3/`. All paths
in this document are relative to `ver_0.3/`.

---

## 1. Goal and research question

Build a mechanism that switches Slurm's multifactor priority weights while the cluster runs, and
simulate it to answer:

> Can switching priority weights based on the live cluster state adapt to changing workloads
> and provide better overall service than a fixed weight setting: the neutral configuration
> (C0) or a typical site setting (B1)?

What counts as "better" is defined in §8.1 and §8.6.

### Specified in this document
- Turning the trace into workloads that fit the simulated cluster (Step 1).
- A 9-class job classification (Step 2).
- Four priority configurations: favor one job size class (or none), then shortest time
  limit, then fairness (Step 3).
- The queue states that select a configuration (Step 4, §6).
- The mechanism that switches configurations while the simulation runs (Step 5, §7).
- Simulation of the full setup and its evaluation (Step 6, §8).
- The revised strategy and its one-day setup (§9).

### Out of scope
- Changing node selection or placement (`SelectType`, `LLN`, node weights). Only priority
  settings change.
- GPUs, multiple partitions, job dependencies, reservations, preemption. (The three size
  QOS of §5 only carry priority.)
- Changing what jobs request. Jobs keep their trace CPU, memory and time-limit requests.
- Running on a real cluster. Everything is tested in the UB Slurm Simulator. §7.4 describes
  how the same policy would run on a real cluster, but that path is not built or tested.

---

## 2. System under study

### 2.1 Simulated cluster

| Item | Value |
|---|---|
| Nodes | 16, `n01`–`n16` |
| Per node | 2 sockets × 16 cores = 32 cores, `RealMemory=128000` (MB), no GPUs |
| Totals | 512 cores, 2,048,000 MB (2 TB) |
| Memory per core | 4,000 MB |
| Partition | `normal`, all nodes, `MaxTime=7-00:00:00`, default |
| QOS | `small`, `medium`, `large`: one per size class (§4.1), identical limits, used only to carry priority (§5). `normal` exists but is unused. |
| Scheduler | Slurm default (`SchedulerType=sched/backfill`, default backfill parameters) |
| Job limit | `MaxJobCount=200000`. Slurm's default of 10,000 rejected submissions on `X`'s flood day (task 3.4); 200,000 is above any workload's whole job count |
| Resource selection | `select/cons_tres` with `CR_Core_Memory`, so memory is a consumable resource |
| Priority plugin | `priority/multifactor` |
| Priority recalculation | `PriorityCalcPeriod=1` (every minute; tunable later) |
| Accounting | `slurmdbd`, needed for fair-share usage |
| Weekly capacity | 86,016 core-hours and 344,064 GB-hours |

### 2.2 Static `slurm.conf` priority keys

These stay fixed for a run. Only the weight keys and QOS priorities in §5 change. The one
exception is B1 (§8.2), a fixed reference setting for Step 6 with its own static keys.

```
PriorityType=priority/multifactor
PriorityCalcPeriod=1
PriorityDecayHalfLife=7-0          # Slurm default; tunable later
PriorityMaxAge=1-0                 # age factor saturates after one day
PriorityFavorSmall=NO              # with the flag below: shortest time limit first (§5.1)
PriorityFlags=SMALL_RELATIVE_TO_TIME
PriorityWeightPartition=0          # one partition, constant
Include priority_weights.conf      # PriorityWeight{Age,QOS,Fairshare,JobSize,TRES} of one configuration (§5)
```

### 2.3 Accounts and fair share
- One Slurm account for each trace `account`, and one user association for each
  (user, account) pair seen in the workload.
- Equal shares: every account has `RawShares=1` under `root`, and every user has `RawShares=1`
  within their account. The default fair-share algorithm (Fair Tree) is used.
- Fairness is considered at the **account** level first and the user level second.
- Every user may submit to every size QOS. Each configuration sets the three QOS priorities
  (`config/priority/<id>.qos`).

---

## 3. Input data and workload builder (Step 1)

### 3.1 Trace

`dataset/01.tsv` … `06.tsv`: one file per month, from 2024-01-01 to 2024-06-30. There are
23,539,150 jobs in about 3.1 GB of tab-separated text with a header row. The files are the
first half of the public IN2P3 Computing Center 2024 workload dataset (Cochard & Simon,
arXiv:2606.05914; doi:10.5281/zenodo.18668107, CC BY 4.0, see `NOTICE.md`), which documents the fields. Each monthly file holds the jobs that *ended*
that month, cut at local (Europe/Paris) midnight. Timestamps are epoch seconds.

| Column | Meaning | Use |
|---|---|---|
| `jobid` | trace job id | provenance |
| `state` | completed, failed, cancelled, timeout, out_of_memory, node_fail | reporting only |
| `account`, `user` | anonymized ids | fair-share entities |
| `partition` | htc, hpc, htc_highmem, flash, gpu, gpu_interactive, htc_interactive, htc_daemon | filter |
| `submit`, `eligible`, `start`, `end` | epoch seconds | submit time; start/end for validation |
| `timelimit` | requested limit, seconds | `-t` |
| `elapsed` | actual run time, seconds | simulated run time |
| `allocmem` | allocated memory, MB (assumed; confirmed in Phase 1) | `--mem` |
| `alloccpus` | allocated cores | `-n` |
| `allocgpus` | GPUs | filter |
| `started` | 1 if the job ever ran | filter |
| `hostnames` | node list | filter (multi-node) |
| `maxrss`, `totalcpu`, `maxdiskwrite`, `nsteps`, `el9` | — | unused |

Profile of January (from a pass over `01.tsv`), for orientation:
- 3,504,369 jobs, 399 users, 78 accounts, 291 distinct hosts on the source cluster.
- 95% of jobs use 1 core, and 99.3% are in `htc`.
- The first week (Jan 1–7) offers about **17×** this cluster's weekly CPU capacity and about
  **28×** its memory capacity, counting actual run time.
- Jobs average about 6.6 GB per core-hour, against 4 GB per core on these nodes. **Memory is
  the bottleneck:** when memory is fully allocated, CPU allocation tops out near 60%. This
  matters for utilization, which is measured on cluster state (§5.5).

Confirmed in Phase 1 (`results/profile/assumptions.csv`):
- `allocmem` and `maxrss` are in MB. The largest request on the 128 GB `hpc` nodes is
  125,000.
- `elapsed = end − start` for 99.997% of jobs that ran.
- Only `hpc` jobs span several nodes.
- `timelimit` is in seconds and always a whole number of minutes.
- Over all six months, a week offers 21–37× this cluster's memory capacity and 14–36× its CPU
  capacity (`results/profile/weekly.csv`).

The simulator's job-trace format, `--mem`, `-t` and per-job `--uid` are confirmed by its
documentation; the smoke run checks them in practice.

### 3.2 Filters
A trace job enters a workload only if all of these hold:

1. `partition` ∈ {htc, hpc, htc_highmem, flash}. GPU, interactive and daemon partitions are
   dropped.
2. `allocgpus = 0` and `started = 1`. Jobs that never ran are dropped.
3. It fits on one node: `hostnames` names one host, `alloccpus ≤ 32`, `allocmem ≤ 128000`.
4. `timelimit ≤ 604800` (7 days, the partition `MaxTime`).

In January these filters keep 98.2% of jobs.

### 3.3 Field mapping

| Workload field | Rule |
|---|---|
| `submit_s` | `submit − window_start` (seconds from the start of the scenario) |
| `runtime_s` | `max(1, min(elapsed, timelimit))` |
| `timelimit_min` | `ceil(timelimit / 60)`; Slurm limits are in minutes |
| `cpus` | `alloccpus` |
| `mem_mb` | `allocmem` (per job, single node) |
| `user`, `account` | unchanged trace ids |
| `class` | from §4 |
| `qos` | the size part of `class`: `sm` → `small`, `med` → `medium`, `lg` → `large` |
| `src_jobid`, `src_state` | provenance |

Every job's partition becomes `normal`; its QOS is its size class's QOS.

### 3.4 Scaling to fit the cluster
The aggregate load must also fit, not just each job. Offered load over the submission window
`T`:

```
ρ_cpu = Σ cpus·runtime  / (512 · T)
ρ_mem = Σ mem_mb·runtime / (2,048,000 · T)
ρ     = max(ρ_cpu, ρ_mem)        # in practice ρ_mem
```

- **Method:** seeded Bernoulli thinning. Each filtered job is kept with probability `p`, and `p`
  is solved so that `ρ` equals the target `ρ*`. Thinning keeps the trace's daily and weekly
  shape and each account's relative share.
- **Default target:** `ρ* = 0.95`. Queues form at peaks and drain in troughs, which gives
  priority something to decide. The builder accepts any `ρ*`, so other load levels can be
  built later.
- **Optional class quotas:** thin per class with separate rates, to guarantee a minimum count
  per class (default 200 per class per week) while still meeting `ρ*`.
- At `ρ* = 0.95`, one trace week becomes about 18k–28k jobs, depending on the week and seed
  (`results/workloads/summary.csv`).
- Thinning is deterministic for a seed: jobs are ordered by a seeded uniform draw, and the
  kept set is the prefix whose load is closest to `ρ*`. That is Bernoulli thinning with a
  solved `p`.

### 3.5 Scenarios

| Id | Purpose | Construction |
|---|---|---|
| `K` (calibration) | Calibrate the weights (§5.4) and anything tuned later. Kept separate from the evaluation weeks so nothing is tuned on the data it is judged on. | A typical trace week, thinned to `ρ*`. |
| `N` (natural) | Evaluation week with realistic, gently varying load. | A different typical week, thinned to `ρ*`. |
| `X` (shifting mix) | A week whose demand changes day by day, so a change of weights has something to respond to. | Seven one-day segments of real trace jobs, re-timed. Each segment keeps load near `ρ*` but changes who is asking: (1) natural mix; (2) small-short flood; (3) large-long heavy; (4) one account submitting about half the demand; (5) memory-heavy medium jobs; (6) natural mix; (7) alternating bursts of (2) and (3). |
| `Y` (overlapping patterns) | Mixed, overlapping changes on an hour scale: a harder, more realistic test than `X`'s one-pattern days. | Natural background at 60% of `ρ*` all week, plus 22 bursts of `X`'s patterns (small-short flood, large-long, one-account, memory-heavy medium). Each burst lasts 3–12 h, starts at a seeded random hour and adds 40% of `ρ*` while it runs. |
| `M` (scale-out) | Longer horizon. Built only after one-week runs work, as the brief says: one week first, scale later. | Four consecutive weeks, and weeks from other months. |

How `X` is built (`config/scenarios.yaml`):
- **Source jobs:** the eligible weeks other than `K` and `N`.
- **Re-timing:** jobs keep their time of day, which preserves the daily cycle.
- **Load:** each segment, and each 6-hour block of the alternating day, is thinned to `ρ*` in
  the resource it saturates. The flood is CPU-bound; the large-long and memory-heavy days are
  memory-bound. So the week's load in either single resource comes out below `ρ*`: memory
  0.91–0.93 and CPU 0.66–0.71 across seeds.
- **Burst account:** the account with the most memory load in the pool (`account026`).
- **Size:** about 85k–88k jobs per week. Half of them are on the small-short flood day.

How `Y` is built (`config/scenarios.yaml`, `overlay`):
- **Source and timing:** the same source jobs and time-of-day placement as `X`.
- **Background:** thinned to 60% of `ρ*` on each day.
- **Bursts:** the four patterns are used in turn, in a seeded order, so each appears 5–6 times
  a week. Every burst keeps at least one job, because one multi-day large job can exceed a
  short burst's whole target.
- **Coverage:** start times are random, so some hours have no burst and some have two or more.
  Seed 1 has 78 h with none, 41 h with one and 49 h with two or more.
- **Load:** the week's memory load lands at 0.88–0.96 across seeds, and peaks run above `ρ*`
  where bursts overlap.
- **Size:** about 47k–56k jobs per week. Burst details are in
  `results/workloads/Y_bursts.csv`.

"Typical week": a Monday-to-Sunday window whose offered load, class mix and active-account
count are near the median of all full weeks in the trace. Weeks run from Monday 00:00 UTC,
which is 01:00 or 02:00 local time. Three kinds of week are not eligible:
- the holiday week of Jan 1;
- the maintenance week of Mar 11–17, when running jobs were killed on Mar 12;
- the last two weeks (from Jun 17). The files hold jobs by end time, so these weeks are missing
  jobs that ended after June 30.

Picked in Phase 1 from 22 eligible weeks (`results/profile/selection.json`):

| Scenario | Week (UTC) | Why |
|---|---|---|
| `N` | 2024-05-20 to 2024-05-26 | most typical eligible week |
| `K` | 2024-01-29 to 2024-02-04 | next most typical week at least two weeks from `N` |

### 3.6 Builder outputs
For each scenario and seed, under `workloads/traces/<scenario>-s<seed>/`:
- `jobs.parquet`: the table from §3.3.
- `events.txt`: the job submissions in the simulator's job-trace format (below).
- `accounts.txt`: the accounts, users and associations to create with `sacctmgr`.
- `manifest.json`: source window, filters, seed, `p`, target and achieved `ρ_cpu`/`ρ_mem`,
  per-class counts, and SHA-256 of each output.

One `events.txt` line (format confirmed against the pinned simulator in Phase 1). Job names
run from `jobid_1001` in submission order, matching Slurm's job ids:

```
-dt <submit_s> -e submit_batch_job | -J jobid_<id> -sim-walltime <runtime_s> --uid=<user> -t <timelimit_min> -n <cpus> --ntasks-per-node=<cpus> -N 1 --mem=<mem_mb> -A <account> -p normal -q <qos> pseudo.job
```

Requirements: the same inputs and seed give byte-identical outputs. The builder reads
`dataset/` and never writes to it.

---

## 4. Job classification (Step 2)

### 4.1 Resource size
A job's **footprint** is the fraction of one node it occupies in its tighter dimension:

```
f = max(cpus / 32, mem_mb / 128000)
```

| Size | Footprint | Equivalent upper bound |
|---|---|---|
| Small | `f ≤ 1/16` | ≤ 2 cores and ≤ 8,000 MB |
| Medium | `1/16 < f ≤ 1/4` | ≤ 8 cores and ≤ 32,000 MB |
| Large | `f > 1/4` | up to a full node |

### 4.2 Time limit
Classes use the **requested** limit, since that is what the scheduler sees. Actual run time is
not used.

| Length | Time limit |
|---|---|
| Short | ≤ 4 h |
| Medium | > 4 h and ≤ 24 h |
| Long | > 24 h and ≤ 7 d |

### 4.3 The nine classes
The brief numbers the LARGE classes 4–6 again; this spec numbers them 7–9. Shares are for the
filtered January jobs.

| # | Class | Jobs | Core-hours | Memory-hours |
|---|---|---|---|---|
| 1 | `sm-short` | 39.9% | 5.2% | 2.8% |
| 2 | `sm-med` | 31.6% | 19.4% | 15.0% |
| 3 | `sm-long` | 14.4% | 23.7% | 16.4% |
| 4 | `med-short` | 1.7% | 0.2% | 0.2% |
| 5 | `med-med` | 1.9% | 1.0% | 1.3% |
| 6 | `med-long` | 9.1% | 27.4% | 35.2% |
| 7 | `lg-short` | 0.2% | 0.2% | 0.2% |
| 8 | `lg-med` | 0.6% | 2.7% | 4.0% |
| 9 | `lg-long` | 0.7% | 20.2% | 25.0% |

Most jobs are small, but most of the load is long. Thresholds live in `config/classes.yaml`,
not in code.

**Frozen in Phase 1.** All nine classes are populated in every month from January to June
(`results/profile/classes_by_month.csv`), so the thresholds stay as above. The mix moves a lot
from month to month: `sm-short` is 9–40% of jobs, and `lg-med` is 0.3–19%.

### 4.4 Rules
- Boundaries are inclusive on the upper side.
- Classification is deterministic and depends only on `cpus`, `mem_mb` and `timelimit`.
- Every job gets exactly one class. The class is stored in `jobs.parquet` and used in every
  per-class metric.

---

## 5. Priority configurations (Step 3)

The brief lists six orderings of three goals: fairness, utilization and load balance. On
2026-11-26 they were replaced, on request, by configurations built for four queue scenarios.
This section supersedes the brief's WEIGHT CONFIGURATIONS list.

| Queue scenario | Configuration |
|---|---|
| Many large jobs waiting | C1: favor large |
| Many small jobs waiting | C2: favor small |
| Many medium jobs waiting | C3: favor medium |
| A mix | C0: neutral |

Every configuration orders waiting jobs by **size class preference, then shortest time
limit, then fairness**. How the scenarios are detected is part of Step 4 (PLAN 2.1).

Utilization and load balance are no longer priority factors. Both are measured on cluster
state (§5.5). Phase 1 showed why priority cannot carry them:
- Slurm's size factors only ever favor bigger, or only ever favor smaller, jobs.
- Priority barely changes how evenly the nodes are used, because Slurm's default placement
  fills the low-numbered nodes first.

### 5.1 Slurm factors

| Criterion | Slurm factor | How it is computed |
|---|---|---|
| Size class | QOS (`PriorityWeightQOS`) | Every job runs in the QOS of its size class: `small`, `medium` or `large` (§4.1, §3.3). The three QOS have identical limits. A configuration sets their priorities, and Slurm's factor is the QOS priority divided by the largest QOS priority. |
| Shortest time limit | Job size (`PriorityWeightJobSize`) with `SMALL_RELATIVE_TO_TIME` and `PriorityFavorSmall=NO` | `max(32, cpus) / T_min / 512`. Every single-node job counts as at least one node's average CPUs (32), so only the time limit matters, and shorter limits score higher. |
| Fairness | Fair-share (`PriorityWeightFairshare`) | Fair Tree with equal shares (§2.3). |
| Tie-breaker | Age (`PriorityWeightAge=500`) | Same in every configuration; saturates after 1 day. |

TRES weights are 0.

**Why one QOS per size class.** Slurm's own size factors (TRES, and job size without the
flag) are monotonic, so none of them can favor *medium* jobs. A label QOS per class gives any
class preference with built-in factors only. Alternatives considered:
- A custom site-factor plugin (C code in the simulator).
- One partition per class, which would change scheduling itself.
- TRES weights, which can only favor large jobs.

**Job-size factor check** (pinned source and simulator logs). Computed factors match Slurm's
logged values to 5×10⁻⁷. `PriorityFavorSmall=YES` would turn the factor into `1 − x` and favor
*long* jobs; the first draft of this spec had that wrong.

### 5.2 Tiers

| Criterion | Target | Weight |
|---|---|---|
| Size class | **Strict**: one step between neighbouring classes outweighs everything else combined | `W_QOS = ⌈(W_JobSize · 0.0625 + W_Fairshare + W_Age + 1) / step⌉` |
| Shortest time limit | Typical gap of 2,000 points between two waiting jobs of the same class | `W_JobSize = 2000 / s_time` |
| Fairness | Typical gap of 1,000 points between two waiting jobs of the same class | `W_Fairshare = 1000 / s_fs` |
| Age | 500 at most | `PriorityWeightAge=500`, `PriorityMaxAge=1-0` |

- **The strict bound.** `step` is the gap between neighbouring normalized QOS priorities: 0.5
  for graded configurations, 1.0 for favor medium. `0.0625` is the largest job-size factor,
  reached by a 1-minute limit. So the favored class always comes first.
- **Strict was chosen 2026-11-26.** With soft tiers (4,000 points per step), short limits
  routinely outweighed the size preference. The time factor grows as `1/T`, so a 30-minute
  job scores about 227,000 points more than a 1-day job. The favored class then led in only
  77–89% of cross-class pairs.
- **Within a class the tiers stay soft.** A very short limit can outrank a fairer job.

### 5.3 The configurations

| Id | Name | QOS priority (small / medium / large) | Normalized QOS factor |
|---|---|---|---|
| C0 | neutral (mix) | 0 / 0 / 0 | 0 / 0 / 0 |
| C1 | favor large | 0 / 50 / 100 | 0 / 0.5 / 1 |
| C2 | favor small | 100 / 50 / 0 | 1 / 0.5 / 0 |
| C3 | favor medium | 0 / 100 / 0 | 0 / 1 / 0 |

- C1 and C2 are graded: favoring large also puts medium ahead of small.
- Favor medium treats small and large equally.
- Baseline **B0 (FIFO)** has all weights 0 and all QOS priorities 0. Jobs go in submit order,
  and backfill still applies.
- Each configuration is two files: `config/priority/<id>.conf` (weights) and `<id>.qos` (QOS
  priorities). `sim/weights.py render` writes both from `config/weights.yaml` and
  `config/factor_scales.yaml`.

### 5.4 Weight calibration

Slurm normalizes each factor to 0–1, but their spreads among real jobs differ enormously. The
time and fairness weights are therefore scaled by each factor's typical gap between two
waiting jobs: its Gini mean difference.

```
s_g = median over (hourly snapshot, size class) of  mean |φ_g(i) − φ_g(j)|
      over waiting jobs i ≠ j of the same class
```

- **Waiting jobs, not the whole workload.** Priority only orders the queue, and the queue is
  not a random sample of the workload. Large jobs pile up, and short-limit jobs start quickly.
- **Within a class.** With size strictly first, time limit and fairness only order jobs of
  the same class.
- **Per configuration.** Each configuration reshapes its own queue: favoring short limits
  leaves the queue with jobs whose limits are alike. So each configuration's scales come from
  its own check run.
- **Gini mean difference, not P95 − P5.** A first draft used P95 − P5, but over 95% of jobs
  ask for 1 core, which made that spread 0 for the CPU factor.

**Procedure** (`sim/check_configs.py` runs B0 and every configuration on the first 36 h of
`K-s1` with `DebugFlags=Priority`; `sim/weights.py calibrate` measures the scales):

| Pass | Design | Scales from | Outcome |
|---|---|---|---|
| v3a | soft size; then fairness, then time | pooled waiting jobs of an earlier check | favored class first in 66–93% of cross-class pairs (fairness overrides) |
| v3b | soft size; then time, then fairness | same | 77–89% (short limits override) |
| v3c | **strict size**; then time, then fairness | each configuration's own v3b queue, within classes | see §5.5 |

Earlier designs went through the same steps:
- the six three-goal orderings (passes 1–3);
- the four two-goal pairings (v2a).

Their results are in `results/check/`.

**Weights used in v3c** (`config/priority/*.conf`):

| Id | QOS | Job size (time) | Fair-share | Age |
|---|---|---|---|---|
| C0 | 0 | 268,565,244 | 6,174 | 500 |
| C1 | 32,981,060 | 263,726,990 | 7,092 | 500 |
| C2 | 27,420,378 | 219,272,039 | 5,185 | 500 |
| C3 | 16,431,432 | 262,807,945 | 5,434 | 500 |

The largest possible priority is about 0.3 billion, inside Slurm's 32-bit limit.

### 5.5 Verification

Per configuration, over hourly snapshots of the waiting queue in the check runs:
- Slurm's logged weights equal the rendered file, and every job's QOS factor equals its
  class's configured value.
- **Size first:** in every pair of waiting jobs from classes with different QOS factors, the
  more favored job has the higher priority (strict: all pairs).
- **Then time, then fairness:** among waiting jobs of the same class, the typical time-limit
  gap exceeds the typical fair-share gap.
- **Cluster state over the window**, reported for comparison and not a pass criterion:
  - node imbalance: the standard deviation across the 16 nodes of per-node utilization
    `(CPU + memory) / 2`. **Load balance is measured on the cluster, not the queue.**
  - utilization;
  - mean wait.

**Result (pass v3c, `results/check/configs_v3c.json`).** In all five runs, every job ran as
specified, the logged weights match, and every QOS factor is correct.

| Id | Favored class first | Within class: time / fairness gap | Node imbalance σ | Utilization | Mean wait |
|---|---|---|---|---|---|
| B0 | – | – | 0.210 | 0.61 | 72 min |
| C0 | – | 1,976 / 1,137 | 0.192 | 0.62 | 17 min |
| C1 | 100% | 1,966 / 929 | 0.195 | 0.62 | 24 min |
| C2 | 100% | 2,335 / 1,152 | 0.202 | 0.61 | 13 min |
| C3 | 100% | 1,915 / 1,001 | 0.210 | 0.61 | 13 min |

All four configurations pass.

These cluster numbers come from single 36-hour runs, and the simulator varies from run to
run. Two FIFO runs of the same slice gave mean waits of 88 and 51 minutes. So they show
direction, not effect sizes; Step 6 needs several runs per configuration. Node imbalance
barely moves under any configuration (σ 0.19–0.21), because Slurm's default placement fills
`n01` and `n02` (85–89% busy) long before `n07`–`n10` (40–50%).

---

## 6. Queue states that select a configuration (Step 4)

### 6.1 States and configurations

At regular simulated times (**ticks**), the controller reads the waiting queue, decides which
of four states it is in, and selects that state's configuration (§5.3):

| State | Meaning | Configuration |
|---|---|---|
| `large` | Unusually many large jobs waiting | C1: favor large |
| `small` | Unusually many small jobs waiting | C2: favor small |
| `medium` | Unusually many medium jobs waiting | C3: favor medium |
| `mix` | No class stands out | C0: neutral |

### 6.2 What is measured

At each tick, the waiting jobs (pending and eligible) are counted by size class:
`n_small`, `n_medium`, `n_large`, with total `n`. The signal is each class's **share of the
waiting jobs**, `s_c = n_c / n`.

A share alone cannot be compared across classes, because the classes have very different
normal levels. Over the FIFO run of the full `K-s1` week (ticks every 10 minutes with at
least 20 jobs waiting):

| Class | Median share | 10th–90th percentile |
|---|---|---|
| small | 0.90 | 0.74–0.94 |
| medium | 0.08 | 0.05–0.20 |
| large | 0.01 | 0.00–0.05 |

So small jobs are always the majority, and a fixed share threshold would always pick
`small`. A ratio to the median would fire for `large` on tiny changes (1% to 2%) and never
for `small` (it cannot pass 1.11×). In that week, a ratio rule at 1.5× would put `large` in
27% of ticks and `small` in none.

### 6.3 Normalization: each class against its own range

Each share is converted to a **percentile rank** `P_c` within that class's own distribution
in a calibration run. A class is unusually present when its share is high *for that class*:
- small at 0.95 might be its 95th percentile;
- large at 0.05 its 90th.

That puts the three classes on one scale.

**Calibration run:** the full `K-s1` week under C0 (neutral), so no class is favored, with
ticks every 10 minutes and at least 20 jobs waiting. The percentile tables go to
`config/triggers.yaml`. Calibration uses scenario `K` only.

### 6.4 Decision rule

At each tick:

1. **Gate.** If fewer than `n_min = 20` jobs are waiting, keep the current configuration.
   Priority hardly matters with a short queue.
2. **Candidate.** Let `c*` be the class with the highest `P_c`.
   - If `P_c* ≥ P_enter` (80), the candidate state is `c*`.
   - Otherwise the candidate state is `mix`.
3. **Hysteresis.** Leave the current state only if all of these hold:
   - the candidate has been the same for `k = 2` consecutive ticks;
   - the current state has lasted its minimum stay `T_dwell` (time since the last switch;
     60 minutes by default, set for every state at once or per state, §6.6);
   - when the current state is a class `c`, its `P_c` has dropped below `P_exit` (60), or
     another class has reached `P_enter` with a higher percentile than `c`.
4. **Output.** The state's configuration (§6.1), and whether it changed.

The controller starts in `mix` (C0). Every tick is logged with its inputs and decision
(§7.5).

### 6.5 Feedback

The active configuration changes the signal it reads. Favoring a class makes its jobs start
sooner, which lowers that class's share of the waiting queue and can end the state that
selected it. Hysteresis and the dwell time limit how fast this can flip.

Step 6 will report switch rates and reversals. If they are high, the alternative signal in
§6.6 (Q-A) is the first thing to try.

**Measured in Phase 2** (the adaptive `K-s1` week, task 2.6): the feedback is real.
- Over the 7 submission days the controller switched 46 times (6.6 a day). Replaying the
  policy over the neutral week had predicted 4.3 a day.
- 13 switches (28%) returned to the previous state within 2 hours, and 21 of the 45 gaps
  between switches were at the 60-minute minimum.
- Time in each state: mix 48%, small 24%, large 22%, medium 6%.

The flapping comes from small and medium. Every time either was left, it was because its own
share had fallen below `P_exit`:

| State | Stays | Median stay | Left at the 60-min minimum | Reversed within 2 h |
|---|---|---|---|---|
| small | 16 | 80 min | 8 | 10 |
| medium | 9 | 60 min | 8 | 2 |
| large | 9 | 160 min | 2 | 5 |
| mix | 11 | 140 min | 3 | 5 |

Large jobs start slowly, so favoring them does not empty the queue as fast. Large usually
ended because another class overtook it. This is why the minimum stay can be set per state.

Replaying the policy offline over the queue this run saw (open loop: it cannot show how each
switch would change the queue) gives:

| Minimum stay | Switches a day | Time in mix / small / medium / large |
|---|---|---|
| 60 min for every state (this run) | 6.6 | 48 / 24 / 6 / 22% |
| 120 min for small and medium, 60 for large and mix | 4.9 | 43 / 26 / 8 / 22% |
| 120 min for every state | 4.3 | 45 / 25 / 7 / 24% |

Whether fewer switches gives shorter waits needs closed-loop runs (Step 6).

### 6.6 Parameters and open questions

| Parameter | Default | Where |
|---|---|---|
| Tick interval `Δ` | 10 simulated minutes | `config/triggers.yaml` |
| Minimum waiting jobs `n_min` | 20 | same |
| Enter / exit percentile | 80 / 60 | same |
| Persistence `k` | 2 ticks | same |
| Minimum stay `T_dwell` | 60 minutes for every state; `dwell_s` may instead be a table with one value per state (`mix`, `small`, `medium`, `large`) | same |
| Calibration | `K-s1` week under C0 | same |

**Open questions** (defaults approved 2026-11-26):

| # | Question | Default |
|---|---|---|
| Q-A | Signal: the waiting queue, as framed by the queue scenarios, or recent **arrivals** by class (last hour), which the active configuration cannot affect | Waiting queue |
| Q-B | Count jobs ("number of jobs"), or weigh them by requested resources × time limit | Count |
| Q-C | Percentile thresholds and dwell | 80 / 60, 60 minutes |

---

## 7. Configuration change mechanism (Step 5)

### 7.1 Constraint from Phase 1

The simulator never starts `slurmctld`'s RPC thread. So while a simulation runs, no Slurm
command can read state or reconfigure the controller (`sim/README.md`). Simulated time also
exists only inside the controller, as a clock that jumps from event to event.

The mechanism therefore runs **inside the simulator's event loop**, as a small patch to the
pinned simulator source. The decision logic stays outside, in Python, so it can be tested
and replayed on its own.

### 7.2 Components

```
 slurmctld (simulated)                                     controller/ (Python)
 ┌──────────────────────────────────────────┐   state.json  ┌───────────────────────┐
 │ SIM_POLICY_TICK every Δ                   ├──────────────▶│ policy.decide(state,  │
 │   1. write snapshot                       │               │   memory, params)     │
 │   2. run PolicyCommand (blocking)         │◀──────────────┤ → decision.json       │
 │   3. if switch: apply configuration       │ decision.json │ (pure function; keeps │
 │      - priority weights → reconfig        │               │  hysteresis memory in │
 │      - QOS priorities → assoc_mgr update  │               │  a small state file)  │
 │      - recompute priorities now           │               └───────────────────────┘
 │   4. log the tick                         │
 └──────────────────────────────────────────┘
```

| Component | Where | Responsibility |
|---|---|---|
| Policy tick | patch to `contribs/sim/` (new event `SIM_POLICY_TICK`) | Fires every `Δ` simulated seconds from the first job's submission, and runs steps 1–4. |
| Snapshot | patch | Writes `state.json`: simulated time, active configuration, jobs submitted so far per QOS (§8.3), and for each waiting job its id, QOS, CPUs, memory, time limit, account and time waited; plus allocated CPU and memory per node. |
| Policy | `controller/policy.py` | A pure function of the snapshot, its own small memory (current state, candidate streak, last switch time) and the parameters. Returns the configuration and the reason. No I/O. |
| Command | `controller/tick.py`, run as `PolicyCommand` | Reads the snapshot and memory, calls the policy, writes `decision.json` and the updated memory, and appends to the controller log. |
| Apply | patch | Sets `slurm_conf.priority_weight_*` from the configuration's `.conf` file and calls the priority plugin's reconfigure entry. It applies the three QOS priorities from the `.qos` file through the accounting manager's QOS update, which also recomputes Slurm's normalized QOS priorities. Then it schedules an immediate priority recalculation. |
| Scheduled switch | patch to the events-file parser | A new event `-dt <s> -e set_priority_config \| <id>` applies a configuration at a fixed time through the same apply step. Used to test the apply step and for fixed schedules. |

Settings go in the run's `sim.conf`: `PolicyTickSeconds`, `PolicyCommand`, `PolicyDir`,
`InitialConfig`. With no `PolicyCommand`, a run behaves exactly as today. Static runs and
the Phase 1 checks are unchanged.

### 7.3 Behaviour

- **Latency.** A switch takes effect in the same simulated minute: priorities are
  recalculated right after it is applied.
- **Scope.** Only the five `PriorityWeight*` values and the three size-QOS priorities change.
  Jobs, nodes, partitions and the queue are never touched.
- **Failure.** If the command fails or its output is invalid, the configuration stays as it
  is, the failure is logged, and the next tick tries again. There is at most one switch per
  tick.
- **Time cost.** The command runs in real time while the simulated clock follows the real
  clock between events, so each tick lets simulated time move by the command's run time
  (tens of milliseconds). This is logged and expected to be negligible.
- **Reproducibility.** The policy is deterministic. The same snapshots give the same
  decisions offline (replay), which is how online runs are checked.

### 7.4 On a real cluster (specified, not built or tested)

The same `controller/policy.py` would read state from `squeue --json` and `sinfo --json`.
It would apply a configuration by:
- rewriting the `Include`d weight file and running `scontrol reconfigure`;
- running `sacctmgr -i modify qos <name> set priority=<p>` for the three QOS.

A `dry-run` mode would log decisions without applying them.

### 7.5 Controller log (one JSON line per tick)

```json
{"t_sim": "2024-01-30T10:20:00", "waiting": 412,
 "counts": {"small": 360, "medium": 31, "large": 21},
 "shares": {"small": 0.874, "medium": 0.075, "large": 0.051},
 "percentiles": {"small": 41, "medium": 52, "large": 91},
 "state": "mix", "candidate": "large", "streak": 2, "minutes_since_switch": 130,
 "decision": "switch", "config": "C1", "reason": "large at P91 >= 80 for 2 ticks",
 "command_ms": 38}
```

The simulator also logs each applied switch in `slurmctld.log`
(`policy: switch C0 -> C1 at <time>`).

### 7.6 How Phase 2 is verified

1. **Policy unit tests.** Synthetic snapshots for each state, the gate, the persistence and
   dwell rules, and exit by percentile drop.
2. **Apply test.** Scheduled switches C0 → C1 → C2 → C3 → C0 on a `K` slice with
   `DebugFlags=Priority`. Within one simulated minute of each switch, the logged weights and
   QOS factors must equal the new configuration's, and every job must run as specified.
3. **Replay.** Decisions recomputed offline from the logged snapshots must equal the online
   decisions.
4. **End-to-end week.** An adaptive run of the full `K-s1` week finishes, with every tick
   logged and the run check passing.

**Result (Phase 2).** All four pass:
1. The policy unit tests pass.
2. The apply test passes: every switch recomputed all waiting jobs within 2 simulated
   seconds with the new weights and QOS factors. A missing configuration was rejected, and a
   failing command was logged without a switch.
3. Replay reproduced all 1,981 decisions of the adaptive week.
4. The adaptive week finished in 1 h 14 min real time:
   - 1,981 ticks logged on both sides, with no command failures;
   - all 49 requested switches applied, in order;
   - every job ran as specified;
   - each policy command took about 34 ms.

Its mean wait was 84 minutes (neutral C0 week: 120; FIFO: 549). These are single runs, so
they show direction only.

Files: `results/phase2/apply_test.json` and `results/phase2/K-s1-adaptive_summary.json`.

---

## 8. Simulation and evaluation (Step 6)

*Approved 2026-11-26, with the default answers to open questions E-A to E-E (§8.9).*

### 8.1 What "better" means

Step 6 runs the full setup (§3–§7) on weeks it was not tuned on and answers §1's question.
**Better overall service** means shorter waits for the workload as a whole, without making
any size class, utilization or fairness across accounts noticeably worse. §8.6 turns this
into pass/fail rules.

Everything the policies use was fixed on `K`: weights (§5.4), percentile tables (§6.3) and
minimum stays (§6.5). B1 is taken as published, with no tuning at all. Evaluation uses only
`N`, `X` and `Y` (§3.5), and nothing is tuned on them.

### 8.2 What is compared

| Id | Kind | Setting |
|---|---|---|
| B1 | static | A typical site setting: SchedMD's multifactor example, fair share first (below) |
| C0 | static | neutral (§5.3) |
| A1 | adaptive | The Phase 2 trigger: waiting-queue shares, 60-minute minimum stay in every state (§6) |
| A2 | adaptive | A1 with minimum stays of 120 min for small and medium, 60 min for large and mix (§6.5) |
| A3 | adaptive | A1 with the arrivals signal (§8.3) in place of the waiting queue |

All adaptive runs start in `mix` (C0) and use the same thresholds, persistence and tick.

**Fixed settings compared (changed 2026-11-27, requested).** Only C0 and B1. FIFO (B0) and the
single-class configurations C1–C3 run fixed are not compared: C1–C3 exist to be switched to,
and C0 and B1 are the fixed settings a site would choose between. Runs of B0 and C1–C3 made
before the change (all of `N`, and `Y-s1`) are kept but left out of the comparison. On
`N-s1`, C2 run fixed had the lowest mean wait of all nine (65 min, against C0's 75 and the
adaptive variants' 88–111), which the report notes.

**B1, the typical site setting.** The configuration example on Slurm's multifactor priority
page (`priority_multifactor.html`), used as published:

```
PriorityDecayHalfLife=14-0
PriorityMaxAge=14-0
PriorityFavorSmall=NO              # no SMALL_RELATIVE_TO_TIME: larger requests score higher
PriorityWeightFairshare=10000
PriorityWeightAge=1000
PriorityWeightJobSize=1000
PriorityWeightPartition=1000       # one partition: the same for every job
PriorityWeightQOS=0
```

- **Kept from §2.2:** `PriorityCalcPeriod=1` (the brief) and TRES weights 0 (the example sets
  none). Jobs keep their size QOS, which has no effect with a QOS weight of 0.
- **Static keys:** B1 never switches, so its runs can differ from §2.2. Its keys replace the
  template's lines; they are not added after them.
- **Expected order:** with the factor gaps measured in §5.4 (about 0.17 in fair share between
  two waiting jobs), fair share decides most of B1's order. Age and job size act as
  tie-breakers.

**The bar.** `S*` is whichever of C0 and B1 has the lower primary metric averaged over all
nine evaluation workloads: the one of the two an operator would pick to use everywhere. The
better of the two on each workload, chosen with hindsight, is also reported.

### 8.3 Arrivals signal (A3)

§6.5 showed the waiting queue answers back: favoring a class empties it, and the state ends.
Arrivals do not depend on the configuration, so they cannot feed back.

- **Signal.** At each tick, each size class's share of the jobs submitted in the last 60
  simulated minutes.
- **Normalization.** As in §6.3, a percentile against that class's own range, taken from the
  `K-s1` workload itself every 10 minutes. No simulation is needed, because arrivals are
  the same under every configuration.
- **Gate.** Hold when fewer than `n_min` (20) jobs are waiting, or fewer than 20 jobs arrived
  in the window.
- **Snapshot.** Finished jobs leave `slurmctld`'s job list after `MinJobAge` (300 s), so
  arrivals cannot be read from it. The hook counts each job by its size QOS (the `-q`
  argument) when the simulator submits it, and `state.json` gains the running totals,
  `"submitted": {"small": n, "medium": n, "large": n}`. The controller keeps the totals of
  recent ticks and takes the difference over the window. This is a change to
  `sim/patches/policy_hook.patch`, so the image is rebuilt before any evaluation run.
- **Check.** At every tick of an A3 run, the logged totals must match the run's sacct submit
  times, and the arrivals must be the totals' difference over the window.

**Calibration (task 3.3, `config/triggers_A3.yaml`, `results/phase3/arrival_calibration.json`).**
Over the `K-s1` week, 981 of 1,008 ticks had at least 20 arrivals in the previous hour (median
145). Median shares: small 0.92, medium 0.07, large 0.00. Large jobs arrive one to five an
hour, so its share is 0 in most windows, and one or two large arrivals put it near the top of
its range. A replay over the week (arrivals for the signal, the C0 run's queue for the gate)
spends 36% of the time in large, 27% in small, 21% in mix and 17% in medium, with 7.9
switches a day. Arrivals do not answer back, so runs should see about the same rate.
Following risk R10, this is reported, not tuned.

**Check result (task 3.3, `results/phase3/image_checks.json`).** On a 24-hour `K-s1` slice,
all 770 ticks matched sacct and the window differences, and replay was exact.

### 8.4 Runs

| Item | Value |
|---|---|
| Workloads | `N`, `X`, `Y` × seeds 1–3: nine workloads |
| Policies | the five in §8.2 |
| Matrix | 5 × 9 = 45 one-week runs |
| Pilot | C0 and A1 on seed 1 of each scenario, run alone: 6 runs |
| Repeat runs | C0 and A1 on seed 1 of each scenario, three runs each: the pilot run, the matrix run and one more, so 6 more runs |
| Total | 57 runs (plus 16 runs of the dropped fixed settings made before the change: B0 and C1–C3 on N-s1–N-s3 and Y-s1) |

- **Same build for every run.** One image (after the A3 change) and the same settings:
  priority every minute, ticks every 10 minutes, no `DebugFlags=Priority` (its log runs to
  gigabytes a week; ordering was verified in §5.5 and §7.6).
- **Each run drains.** Submissions span the 7 days and the run continues until every job has
  ended, as in Phase 2 (`K` took about 14 simulated days).
- **Batches.** The policies of one workload run together as one batch, so host load
  affects them alike. The pilot shows whether the host carries nine at once (memory, CPU)
  and how long `X` and `Y` take. `K` took 1 h 14 min to 1 h 19 min real time per run; `X`
  and `Y` have 2–3.4 times as many jobs.
- **Checks.** Every run must pass `sim/check_run.py` (known simulator issues are reported,
  not failures). Adaptive runs must also pass `controller/summarize.py`: every tick logged on
  both sides, every switch applied, replay exact. A run that fails is rerun once. If it fails
  again, it is excluded and the report says so.

### 8.5 Metrics

Every job of a workload is submitted in its 7-day week, and every run drains, so each job has
a wait (start − submit) and a run time.

**Service**
- **Mean wait**: the primary metric (open question E-A).
- Median and 95th-percentile wait.
- Mean bounded slowdown, `(wait + run) / max(run, 10 min)`.
- Mean and 95th-percentile wait for each size class (small, medium, large), plus mean wait
  for each of the nine classes.

**Cluster state**, from 5-minute samples over the 7-day submission window (§5.5):
- Utilization: mean allocated `(CPU + memory) / 2`, and each separately.
- Node imbalance σ (`sim/runstats.py`, `cluster_balance`). Reported only: priority does not
  change placement (§1), and in Phase 1 σ barely moved under any configuration.
- Makespan: last end minus first submit.

**Fairness**
- Jain's index `(Σx)² / (n·Σx²)` over accounts, where `x` is an account's mean bounded
  slowdown. Accounts with at least 20 jobs. 1 means every account fares the same.

**Adaptation** (adaptive runs)
- Switches a day, reversals within 2 hours, time in each state, and stays at the minimum
  (`controller/summarize.py`).
- `X`: the state over the week against the day patterns, and each policy's mean wait for
  the jobs of each day. Does the adaptive policy track the best static setting day by day?
- `Y`: mean wait of burst jobs and of background jobs (jobs carry their `segment`).
- Policy command time.

### 8.6 Analysis and pass rules

**Paired comparisons.** Policies are compared on the same workload. For each workload, the
result is each adaptive variant's metric against `S*`'s.

**Noise band.** For scenario `s`, the band `b_s` is the larger relative range,
`(max − min) / mean`, of the primary metric over the three C0 runs and over the three A1
runs of seed 1. A difference counts only if it is larger than `b_s` times `S*`'s value.

**Effective on a scenario.** An adaptive variant is effective on `s` when, on all three seeds:
1. its mean wait is lower than `S*`'s by more than the noise band; and
2. these guards hold against `S*` on the same workload (open question E-D):
   - no size class's mean wait is more than 25% higher;
   - utilization is no more than 1 percentage point lower;
   - Jain's index is no more than 0.05 lower.

**Answer to §1.**
- **Yes:** an adaptive variant is effective on both `X` and `Y`, and on `N` it is within the
  noise band of `S*` or better, with the guards holding.
- **Partly:** effective on only one of `X` and `Y`, or effective on both but worse than `S*`
  on `N`.
- **No:** otherwise.

All three variants are reported, not only the best. Picking the best of three on the same
weeks favors it slightly. The scale-up (§8.7) uses new weeks, so it checks that choice.

**Result (task 3.6; `results/phase3/comparison.json`, `results/phase3/fig_*.png`).**
The answer is **no**.

- **The bar:** `S*` is C0, at a mean wait of 142 min over the nine workloads against B1's
  280. C0 is the better fixed setting on 8 of 9 workloads; B1 wins only `X-s2`.
- **Noise bands:** 0.22 on `N`, 0.31 on `X`, 0.24 on `Y`. In all six repeat sets the
  third run, made alongside the `X-s3` batch, came out higher than the other two (by up to
  31% on `X`). The number of runs sharing the host does not explain it, so the bands are
  conservative.
- **No adaptive variant is effective on any scenario.** Of the 27 comparisons with `S*`:
  - 26 are worse than C0 (15 beyond the noise band) and 1 is better;
  - the only win beyond noise, A3 on `N-s2` (−25%), fails the small-job guard;
  - the only run within noise with every guard holding is A3 on `X-s1` (+7%);
  - the small-job guard fails in 22 of 27, utilization in 13, fairness in none.

Mean wait in minutes, mean of the three seeds:

| Scenario | C0 | B1 | A1 | A2 | A3 |
|---|---|---|---|---|---|
| `N` | **73** | 154 | 94 | 83 | 82 |
| `X` | **321** | 547 | 412 | 417 | 597 |
| `Y` | **33** | 139 | 55 | 60 | 189 |

What the adaptive policies do:
- **They move waiting from medium and large jobs onto small jobs.** On `N`, medium jobs wait
  1.6–4.3 h instead of 6.7 h and large jobs about 15 h instead of 19.5 h (A1, A2), while
  small jobs wait 55–63 min instead of 25. Small jobs are about 90% of all jobs, so the mean
  rises.
- **On `X` they help on the days built for them and lose elsewhere.** They gain on the
  large-long and memory-heavy days and lose on the natural and one-account days
  (`fig_x_days.png`).
- **A3 is the weakest on `X` and `Y`.** One or two large arrivals in an hour make large look
  unusual, so it favors large for long stretches (61% of the `Y` week) and small jobs wait.
- **B1 is erratic on `X`:** 54 min on `X-s2` but 900 min on `X-s3`. Fair share first does not
  protect short jobs, and under `X`'s near-saturated load its outcome swings with the seed.

**While a class is favored (`evaluation/favored.py`, `results/phase3/favored.json`).** Each
job's wait is split across the policy's states. Jobs that spent most of their wait while their
own class was favored are compared with the same jobs in the C0 run of the same workload.
Means are over the three seeds:

| Favored class | `N` (A1 / A2 / A3) | `X` | `Y` |
|---|---|---|---|
| medium | −55 / −65 / −91% | +5 / −11 / −32% | −79 / −80 / −84% |
| large | −33 / −30 / −83% | +57 / +15 / −51% | −1 / −4 / −30% |
| small | +103 / +49 / +26% | +17 / +25 / +31% | +113 / +145 / +368% |

- **Favoring medium works.** Medium jobs wait far less, and on `N` the other jobs' extra
  waiting about cancels it out (A3: a net saving).
- **Favoring large works on `N`, and for A3 elsewhere.** On `N` the other jobs lose more than
  the large jobs gain (A1: 4,300 job-hours saved, 11,500 lost). A3's long large spells on
  `X` and `Y` cost others 230,000–750,000 job-hours.
- **Favoring small never helps small jobs.** C0 already starts short jobs first, and most
  small jobs are short. The small state also starts when a small backlog has built up, often
  after the policy favored large or medium. Small-state periods carry most of the adaptive
  policies' extra waiting.

The comparison uses a separate C0 run, so it carries run-to-run noise. It also folds in the
policy's own history: a backlog built up under one state is waited out under the next.

### 8.7 Scale-up (`M`)

*Not run: skipped on request (2026-11-27) after the one-week answer was no. `M` was not
built.*

The brief says one week first, scale later. Once the one-week answer is in:
- **`M`:** four consecutive eligible weeks, weeks 11–14 (2024-03-18 to 2024-04-14), thinned
  to `ρ*` like `K` and `N`, seeds 1–3.
- **Policies:** C0, B1 and the best adaptive variant from §8.6. A1 is added if it is not
  the best. That is 9–12 runs, each about four times as long as a week.
- **Questions:**
  - Does the one-week result hold over a month?
  - Do `K`'s percentile tables still fit other months? Under C0, the share of busy ticks at
    or above P80 for each class is about 20% by construction in `K`; report it for each
    week of `M`.

### 8.8 Outputs

- `results/phase3/runs/<scenario>-s<seed>/<policy>/`: raw runs (gitignored).
- `results/phase3/metrics.csv`: one row per run, with every §8.5 metric.
- `results/phase3/comparison.json`: noise bands, `S*`, paired differences, the pass rules
  per scenario and the answer.
- `REPORT.md`: the answer, tables and figures, and limitations:
  - the simulator varies from run to run;
  - placement is fixed;
  - one trace;
  - the rare lost finish event (`sim/README.md`).

### 8.9 Open questions

Defaults approved 2026-11-26.

| # | Question | Default |
|---|---|---|
| E-A | Primary metric: mean wait, or mean bounded slowdown (which weighs short jobs' waits more) | Mean wait; bounded slowdown reported |
| E-B | Adaptive variants to run | A1, A2 and A3 |
| E-C | The bar: the best single static setting over all workloads, or the best per workload | Best single (`S*`); per-workload best reported. Since 2026-11-27 the static settings are C0 and B1 only (§8.2) |
| E-D | Guards against `S*` | Size-class mean wait +25%, utilization −1 point, Jain −0.05 |
| E-E | Repeat runs for the noise band | Three runs of C0 and A1 on seed 1 of each scenario |

---

## 9. Revised strategy (Phase 4)

*Approved 2026-11-27, requested after the Phase 3 answer was no. Open questions (§9.9): S-B
(wait targets), S-C (a 5,000-point boost) and S-G (median; class gate 10% of the waiting
jobs; levels kept) answered; defaults kept for S-A, S-D, S-E and S-F. S-D changed after
task 4.2: two measured days, a 24 h lead-out and a warm start (§9.4).*

### 9.1 What changes and why

The user's revision:
1. drop the state that favors small jobs;
2. use B1 (§8.2) as the baseline policy;
3. trigger a change from the current state of the queue;
4. once a favored state's waiting period is over, return to the baseline and hold it for a
   **stabilization period**, set by evaluation;
5. judge whether the targeted jobs wait less while their state is active, as well as the
   regular metrics;
6. set everything up on one-day workloads of different traffic patterns; test later on
   five-day workloads. After the first build (task 4.2), the setup workloads were lengthened
   to two measured days plus a lead-out, on request (§9.4).

| Phase 3 result (§8.6) | What the revision does about it |
|---|---|
| Favoring small never helped small jobs, and small-state periods carried most of the extra waiting. | No small state. |
| Favoring medium cut medium waits by 55–91% on `N` and `Y`, and favoring large helped large jobs on `N`. | Keeps medium and large as the only states to switch to. |
| A backlog built under one state was waited out under the next, so states chained into each other. | No state-to-state switches. Every favored spell ends in the baseline, and the baseline holds for a set time. |
| The Phase 2–3 triggers asked whether the queue's class mix was unusual, against a calibration run. Calibrated under B1, that would count B1's own large-job backlog as normal. A3's arrivals signal was the weakest on `X` and `Y`. | The trigger asks whether a class's waiting jobs have waited past a target (§9.3). It reads the waiting queue only, and needs no calibration run. |

Under B1 there is room for the two states to help. One-week means: large jobs wait 26 h on
`N` (C0: 19.5 h), and medium jobs wait 19 h on `X` (C0: 11 h).

**Question for Phase 4.** Can temporarily favoring medium or large jobs, triggered when that
class's waiting jobs have waited past a target and always followed by a return to B1, shorten
waits compared with B1 alone? Two parts:
- overall, by the regular metrics;
- for the favored class, while its state is active.

### 9.2 Policy states

| State | Configuration | Weights |
|---|---|---|
| `base` | B1 | B1 as published (§8.2) |
| `medium` | B1M: B1, favor medium | B1, plus `PriorityWeightQOS = 5000` with QOS priorities small 0, medium 100, large 0 |
| `large` | B1L: B1, favor large | B1, plus `PriorityWeightQOS = 5000` with QOS priorities small 0, medium 0, large 100 |

- **Static keys:** adaptive runs use B1's static keys for the whole run (§8.2): decay and
  maximum age of 14 days, no `SMALL_RELATIVE_TO_TIME`, partition weight 1000. The hook
  changes only the five weights and the QOS priorities (§7.3), so all three states share
  those keys. The hook and image need no change.
- **Strength (S-C, answered 2026-11-27: in between).** A favored job gets 5,000 extra
  points over every other job:
  - **The bounds:** soft would be about 2,000 points, one typical fair-share gap. Strict
    would be over 12,000, the largest gap B1's other factors can make (fair share 10000 +
    age 1000 + job size 1000), so the favored class always comes first.
  - **What 5,000 means:** under B1, fair share decides most of the order. The typical
    fair-share gap between two waiting jobs is 0.17 (`config/factor_scales.yaml`), about
    1,700 points, while age and job size add tens to hundreds. So 5,000 points is about three
    typical gaps, and half the fair-share weight.
  - **Effect:** a favored job comes first unless the other job's account is far less used
    than its own, by a fair-share factor about 0.5 higher. Fair share keeps a say for the
    most under-served accounts, and B1's order holds within each class.
  - **Large state:** only large is raised. C1 also put medium second (50), but with a
    partial boost that would give medium half a boost during large spells.
  - 5,000 is also near the geometric midpoint of the two bounds (about 4,900).
- **Rendering:** `sim/weights.py` renders `config/priority/B1M.*` and `B1L.*` from a
  `favored_on` block in `config/weights.yaml`, so the weights are never typed by hand.

**Check (task 4.3; `results/phase4/states_check.json`).** The first 37 h of `D-nat-s1`
under B1, with `DebugFlags=Priority`. Scheduled switches B1 → B1L → B1 → B1M → B1, twice,
from 27 to 35 h, where the warm run has a standing queue. A first placement at 14–22 h found
only 5–8 jobs waiting overnight, so it was moved.
- **Static keys** held in every state: the job-size factor depends on the CPU request only.
- **Switches:** all 8 were applied in order. The first priority calculation came 1.9 s after
  each, covering 99–260 waiting jobs, with the new weights and QOS factors.
- **Boost:** in all 24 snapshots during the spells (94–259 jobs waiting), favored jobs
  carried exactly 5,000 QOS points and every other job 0.
- **Order:** of 152,917 cross-class pairs, the favored job was ahead in 95.7% (large spells
  99.96%, medium spells 94.1%). It was ahead in every pair whose B1 gap was under 5,000.

### 9.3 Trigger and return to baseline

**Signal (S-B, answered 2026-11-27: wait targets).** At each tick, for each candidate class
`c`, the controller takes the class's waiting jobs from the snapshot. It computes `w_c`, the
median of their `waited_s` (time since submit, §7.2), and compares it with a **target** `τ_c`
for that class.

This asks "has this class waited too long?" rather than "is the queue's mix unusual?". So there
is no calibration run and no percentile table (§6.3 is not used). The snapshot already carries
`waited_s`, so the hook does not change.
- **Class gate:** `w_c` counts only when class `c` makes up at least `min_share` (10%) of
  the waiting jobs. The trigger then reacts to a class that is a real part of the queue, not
  to a few leftover jobs.
  - The gate scales with the queue: 40 jobs when 400 are waiting, 4 when 40 are.
  - Over the Phase 2 `K` week under C0, medium passed it at 64% of busy ticks and large at
    45%. B1's queue has not been measured this way; stage 1 reports how often each class
    passes (§9.5).
- **Whole-queue gate:** as in §6.4, nothing triggers when fewer than `n_min` (20) jobs are
  waiting. On a short queue, 10% is one or two jobs, and priority hardly matters there.
- **Candidates:** medium and large. Small is logged (count and median wait) but never
  triggers.
- **Targets (S-G):** three levels are tried (§9.5). Large's target is three times medium's,
  because a large job needs more free room before it can start.

| Level | `τ_medium` | `τ_large` |
|---|---|---|
| tight | 2 h | 6 h |
| middle | 4 h | 12 h |
| loose | 8 h | 24 h |

The levels span the class mean waits B1 gave over the Phase 3 weeks: medium 0.7–19 h, large
2–26 h. Those waits only place the grid; nothing is fitted to them.

**State machine.**

```
            trigger: c ∈ {medium, large} with w_c ≥ τ_c for 2 ticks, c ≥ 10% of the queue
   ┌──────────────┐ ───────────────────────────────────────────▶ ┌──────────────┐
   │ base (armed) │                                               │ favor c      │
   └──────────────┘ ◀──────┐                                      │ for T_active │
                           │ T_stable elapsed                     └──────┬───────┘
                    ┌──────┴────────────┐                                │ T_active elapsed
                    │ base (stabilizing)│ ◀──────────────────────────────┘
                    │ queue not read    │
                    └───────────────────┘
```

| Rule | Value |
|---|---|
| Tick, persistence | 10 min, 2 ticks, as in §6.4 |
| Gate | Class `c` is at least `min_share` (10%) of the waiting jobs, and at least `n_min` (20) jobs are waiting in all |
| Enter | Only from `base (armed)`, when a candidate has `w_c ≥ τ_c` on 2 consecutive ticks. If both classes do, the one with the larger `w_c / τ_c` wins. |
| Favored spell `T_active` | The waiting period, a fixed length: 60 min for both states by default (S-E; one value per state allowed). No early exit, no switch to the other class. |
| Return | At the first tick after `T_active`, the state goes back to B1, whatever `w_c` is then. `P_exit` is not used. |
| Stabilization `T_stable` | B1 holds for this long, and the trigger is not evaluated. The persistence streak starts again from zero when it ends. Set by evaluation (§9.6) |
| Start | `base (armed)` |

- **Cycle:** one favored spell plus its stabilization lasts `T_active + T_stable`. At most
  `24 h / (T_active + T_stable + 20 min)` spells fit in a day, for example about 10 with
  60 + 60 min.
- **Log (§7.5):** each tick logs, per class, the waiting count, `w_c` and `w_c / τ_c`,
  plus `phase` (`armed`, `active` or `stabilizing`) and the time left in it.
- **No stabilization:** with `T_stable = 0`, the policy can re-enter after the 2-tick
  streak. So the `T_stable = 0` runs measure what the stabilization period adds.
- **Replay:** as in Phase 2, the logged snapshots must reproduce every online decision.

**Built (task 4.4).** `controller/policy.py` (`signal: wait_target`), `config/triggers_A4.yaml`.
- **One switch per tick:**
  - the return to B1 happens at the first tick at or after the spell's end;
  - the stabilization period ends at the first tick at or after its end, and the trigger is
    read from that tick, so a spell can start one tick later;
  - with `T_stable = 0`, the policy is armed at the return tick but first reads the trigger at
    the next one.
- **Gated ticks** (fewer than 20 waiting) keep the streak, as in A1.
- **Per-run settings:** `sim/prepare_run.py` takes per-run overrides of `target_level` and
  `stable_s`, so the setup runs need no extra triggers files.
- **Log:** each tick logs, per class, the waiting count, the median wait and `w_c / τ_c`,
  plus the phase and its time left.
- **Spell statistics:** `controller/summarize.py` reports spells per state, the time in each
  phase, the median wait at the trigger and at the return, and how many spells started at
  the first chance after a stabilization period.

**Check (task 4.4; `results/phase4/a4_slice_check.json`).** The first 36 h of `D-alt-s1`
under A4, with tight targets so that spells occur and a 60-min stabilization period:
- all 1,073 ticks were logged on both sides, with no command failures;
- 4 switches were asked and 4 applied;
- replay was exact, including phase and time left;
- the run check was clean;
- median command time was 40 ms.

Two medium spells ran, each exactly 60 min followed by 60 min of B1; the second started at
the first chance. The median medium wait was 2.3 and 2.5 h at the triggers, and 2.2 h and
3 min at the returns.

Once the flood blocks began, nothing triggered. At hour 28, 2,358 jobs were waiting: 2,348
small, 0 medium and 10 large. So the class gate (10% of the queue) shuts large out while a
flood is on, however long its jobs wait. The setup will show how much that matters.

### 9.4 Setup workloads (`D`)

| Item | Value |
|---|---|
| Name | `D-<pattern>-s<seed>`, seeds 1–3 |
| Patterns | `nat` (natural mix), `flood` (small-short flood), `lglong` (large-long heavy), `acct` (one account submits about half the demand), `mem` (memory-heavy medium), `alt` (natural background at 60% of `ρ*`, with 6-hour blocks alternating a small-short flood and large jobs of any limit, each block adding 40%), `over` (natural background at 60% of `ρ*` plus 24 bursts of 1–3 h at seeded random times, each all small, all medium or all large jobs of any limit, the three in turn, each adding 40% while it runs). `alt` and `over` were redefined on 2026-11-28 (requested). Before, `alt` alternated a flood with large-long jobs and had no background, and `over` had six 3–12 h bursts of the flood, large-long, one-account and memory-heavy patterns. Built as in §3.5. |
| Warm start (S-D) | At time 0, the running set of a busy cluster. Natural pool jobs are drawn in proportion to their run time, because a job running at a random moment is more likely a long one. Each keeps a seeded uniform share of its run time and its own time limit. The set is filled until allocated CPUs or memory reach `ρ*` of the cluster. Not measured, and the same for every pattern of a seed. Added 2026-11-27 (requested) after the first 4.3 check found the cluster still filling. From empty, the cluster reaches 0.72 of its busy-period load after 12 h and 0.93 after 48 h. In `N-s1`, the queue only stood from day 2: a median of 3 and 12 jobs waiting on days 0–1, against 461–608 on days 2–4. |
| Lead-in (S-D) | 12 h of natural mix at `ρ*` after the warm start, so arrivals and a queue are under way when measuring starts. Lead-in jobs run and are scheduled, but are not measured. |
| Measured days (S-D) | 48 h of the pattern from midnight, thinned to target over the whole window. This was one day until 2026-11-27, changed on request. With two days, one big job moves the window's load half as much; at the longest stabilization period about five spells fit; and the loose large target (24 h) can be passed while the pattern still runs. Jobs keep their time of day, so the workload starts at 12:00 with the lead-in. Each job carries `segment`: `leadin`, `leadout`, the pattern key, or for `over` `base` and `burstNN:<name>` as in `Y`. |
| Lead-out (S-D) | 24 h of natural mix at `ρ*` after the measured days. It is run but not measured. Without it, submissions stop when the pattern ends and the queue only drains: late jobs meet no new arrivals and wait less than in steady running, and a favored spell has little left to reorder. Under B1, medium and large jobs waited 19–26 h on average in the Phase 3 weeks, so 24 h covers most measured jobs until they start. |
| Load | Thinned to `ρ* = 0.95` in the saturated resource, as in §3.4 |
| Source (S-F) | Setup draws only from trace weeks 1–12 (Jan–Mar; `K` is week 4). The five-day tests (§9.8) draw only from weeks 13–23 (Apr–Jun; `N` is week 20). Nothing is tuned on the months it is tested on. This is like a site tuning on past months and running on later ones. |
| Size | 21 built (7 patterns × 3 seeds); 12 evaluated (4 patterns × 3 seeds: `nat`, `acct`, `alt`, `over`). Three patterns were dropped from the evaluation on request (2026-11-28). `D-lglong` was not needed. `D-flood` cannot trigger the policy: its measured jobs are all small, so medium and large stay far below 10% of the queue (as in `D-alt`'s flood blocks, §9.3). `D-mem`'s measured jobs are all medium, so a medium boost has nothing to move them ahead of, and their order within the class stays B1's. All three stay built (`D-lglong-s1` holds the pilot runs). Flood and large jobs still appear in `alt`'s blocks, and small, medium and large bursts in `over`. |

Each run drains as in §8.4: submissions span 84 h (12 + 48 + 24), and the run continues until
every job has ended.

**Built (task 4.2; `results/workloads/D_days.csv`, `D_bursts.csv`).** `config/scenarios.yaml`
(`day`) and `workloads/build.py`.
- **Source pool:** the eligible weeks 1–9, 11 and 12. The burst account is `account026`, the
  same as in `X`.
- **Warm start, lead-in and lead-out:** depend on the seed only, so all patterns of a seed
  share them.
  - warm start: 232–287 jobs, holding 0.95–0.96 of memory and 0.75–0.93 of CPUs at time 0;
  - lead-in: 1,411–2,463 jobs, at a load of 0.82–0.95;
  - lead-out: 4,043–4,838 jobs, at a load of 0.95–1.04.
- **Measured-window loads:**
  - Run time counts in full on the day a job is submitted, so one large-long job can carry up
    to 0.41 of a day's memory load, and 0.21 of two days. Thinning keeps the prefix closest
    to the target.
  - With one measured day, the single-pattern days landed at 0.83–0.95 (`D-nat-s1`: the
    next job was a 6.1-day large-long job, which would have taken the day from 0.83 to 1.14).
  - With two days thinned as one window, they land at 0.95–0.96.
- **Uneven days:** each job gets a seeded day in the window, so where jobs are few, the
  split between the two days is uneven. The two `lglong` days run at 0.49–1.43 of memory;
  `nat` days at 0.86–1.13.

| Pattern | Measured jobs (48 h) | Load in the saturated resource |
|---|---|---|
| `nat` | 9,152–11,242 | 0.95–0.96 |
| `flood` | 85,009–86,034 | CPU 0.95 |
| `lglong` | 178–202 | memory 0.95–0.96 |
| `acct` | 6,911–7,103 | memory 0.95 |
| `mem` | 4,810–5,024 | memory 0.95 |
| `alt` | 23,935–24,281 | memory 0.86–0.88 (a flood block loads CPUs and a large block memory, so each resource carries blocks half the time) |
| `over` | 10,262–10,640 | memory 0.92–0.93 (bursts overlap) |

Whole workloads run from 5,864 jobs (`D-lglong-s2`) to 93,462 (`D-flood-s1`); of the four
evaluated patterns, `D-alt` is the largest (about 31k).
- **`D-alt`'s blocks:** each flood block holds 3,356–5,453 jobs at 0.38. Each large block
  holds 74–368 jobs at 0.13–0.43 (median 0.36): a few large jobs carry most of a 6-h block's
  target.
- **`D-over`'s bursts:** 8 of each size class per seed, covering the 48 h about once (51–57
  burst-hours). Over the 48 hours, 15–16 h have no burst, 14–17 h have one, and 16–19 h
  have two or more.
- **Burst loads in `over`:** small bursts sit at 0.33–0.39 and medium at 0.34–0.59. Large
  bursts, 3–826 jobs, sit at 0.00–0.67: in a 1–3 h window, one large job can carry the whole
  target, or the first job drawn can carry almost none.

**Warm-start check (tasks 4.2–4.3; `sim/phase4_checks.py`).**
- **Simulated check** (`results/phase4/warmstart_check.json`). `D-nat-s1` as built was run
  against the same 9,152 measured jobs after a 48 h natural lead-in and no warm start, both
  under B1. The rule, set before the runs: allocated CPUs and memory within 0.05, and the
  measured jobs' mean wait within 30%. **Failed**, and the warm start was the busier one:

  | Over the measured 48 h | Warm start | 48 h lead-in | `N-s1` days 2–4 (B1) |
  |---|---|---|---|
  | Memory / CPU in use | 0.90 / 0.85 | 0.81 / 0.77 | 0.93 / 0.79 |
  | Jobs waiting, median | 52 | 7.5 | 658 |
  | Mean wait of the measured jobs | 29 min | 6 min | |

- **Why the two runs differ.** Count every job as running from its submission. The measured
  jobs give the same 0.69 of memory in both runs; the load carried in from before differs,
  0.24 against 0.13. That load comes from a few long, large jobs, so one seed is a noisy
  yardstick, and this control had less than a settled cluster carries.
- **Check across seeds** (`results/phase4/warmstart_carry.json`; no simulation). Memory
  carried into the measured days, seeds 1–8:

  | Before the measured days | Mean | SD over seeds | First 6 h |
  |---|---|---|---|
  | 7-day lead-in (a settled cluster) | 0.209 | 0.033 | 0.60 |
  | warm start + 12 h lead-in | 0.208 | 0.065 | 0.58 |
  | 48 h lead-in | 0.191 | 0.057 | 0.54 |

- **Decision (2026-11-27, requested).** Keep the warm start, judged by this across-seed match.
  On average it carries what a settled cluster does, but it varies about twice as much from
  seed to seed: seeds 1–3 carry 0.25, 0.28 and 0.12 of memory. Every policy runs on the
  same workloads, so this spreads the workloads' busyness; it does not bias one policy
  against another.
- **The natural days are calm by design.** In the warm run, the queue follows the daily
  cycle: 160–250 jobs waiting from 28 to 44 h, and 5–17 overnight. Setup days are thinned to
  `ρ*` every day, while `N-s1`'s days run at 0.53–1.41. Its midweek queue of 460–610 jobs
  followed two overloaded days (1.31 and 1.41). So most of the setup's pressure comes from
  the other patterns.

### 9.5 What is compared on the setup workloads

| Id | Kind | Setting |
|---|---|---|
| B1 | static | The baseline, and the bar (S-A) |
| C0 | static | Reference only: the best fixed setting in Phase 3, but not the bar. **Not run** in the setup (requested 2026-11-28); only the `D-lglong-s1` pilot has a C0 run. |
| A4-`L`-`T` | adaptive | §9.3 with target level `L` (tight, middle, loose) and `T_stable = T` minutes (S-E) |

The runs come in two stages, because the best stabilization period can depend on how often
the trigger fires:

| Stage | Runs | Count |
|---|---|---|
| 1: targets | B1, A4-tight-60, A4-middle-60 and A4-loose-60 on the 12 workloads | 48 |
| | Repeats: B1 and A4-middle-60 on seed 1 of each pattern, two more runs each | 16 |
| | Choose the target level `L*` (§9.6) | |
| 2: stabilization | A4-`L*`-`T` for `T` ∈ {0, 30, 120, 240, 480}; 60 comes from stage 1 | 60 |
| Total | | 124 runs (238 planned, before `D-lglong`, `D-flood` and `D-mem` were dropped and C0 was left out) |

`L*` = tight (task 4.5, §9.6 stage 1 result), so stage 2 runs A4-tight-`T`. `T_stable` =
120 min (task 4.6, §9.6 stage 2 result): the chosen setting is A4-tight-120.

Batches, checks and reruns follow §8.4, run by `sim/batch.py` from
`config/evaluation_setup.yaml`.
- **Batches:** the runs of a workload run together in one batch. The repeat runs of a
  seed-1 workload are in its batch too, so the noise band measures run-to-run variation
  under the same host conditions every comparison is made under. In Phase 3, the extra
  repeat runs were made in a later batch, and all six came out higher.
- **Parallel runs:** twelve at a time (requested 2026-11-28; ten planned), with workloads
  in seed order, so the heavy `alt` shares the host with light patterns.
- **C0 not run** (requested 2026-11-28): C0 is a reference and takes no part in choosing a
  setting. Its runs were first moved out of stage 1 to run with stage 2, then left out of
  stage 2 too. Stage 2's first start, with C0, was stopped about 8 minutes in and restarted
  without it.
- **Pilot** (2026-11-28): the 9 stage 1 runs on `D-lglong-s1`, including C0, all passed. They
  are kept but left out of the metrics since that pattern was dropped. The 7 runs effectively
  under B1 throughout, the B1 runs and the A4 runs that never fired, gave mean waits of
  123–375 min: a noise band of 0.72 on its 180 measured jobs.
- **Stage 1 run** (2026-11-28): all 64 runs passed at the first attempt, twelve at a time.
  Real time per run: acct 56–67 min, nat 62–108, over 62–96, alt 80–142.
- **Stage 2 run** (2026-11-28): all 60 runs passed at the first attempt, twelve at a time,
  in 7 h 17 min. Real time per run: acct 57–66 min, nat 62–106, over 62–96, alt 80–146.

### 9.6 Metrics and choice of the stabilization period

**Regular metrics.** Those of §8.5, computed on the jobs of the measured days only (not the
lead-in or lead-out). Cluster state is taken over the measured 48 h.

**While a state is active** (`evaluation/favored.py`, extended). Each job's wait is split
across the phases: `active-medium`, `active-large`, `stabilizing`, `armed`. Jobs whose wait
was mostly (at least 50%) in a phase are compared with the same jobs in the B1 run of the same
workload, paired by job name. Three groups:
- **Targeted:** class `c` jobs during `active-c`. This is the question in §9.1.
- **Others:** the other classes during `active-c`, which is the cost.
- **Stabilizing:** all jobs during `stabilizing`. It shows whether the return to B1 settles
  the queue, or the favored spell's backlog lands there.
- **Waiting when a spell began** (added in task 4.7): class `c` jobs, and the others, that
  were already waiting when a `c` spell began. They are chosen by the queue before the spell,
  not by how they fared. The groups above select on the outcome: a job the boost started
  quickly spent most of its short wait in the spell, while one that still waited long did
  not, so those groups flatter the boost.

The net effect is also given, in job-hours saved and lost against B1, per group.

**Adaptation.** Reported for each setting:
- spells per day, by state;
- time in each phase;
- `w_c` at each trigger and at the end of its spell: did the spell bring the class's wait
  down?
- how many spells start at the first armed tick after a stabilization period, which means
  the trigger was still holding.

**Noise band.** Per pattern, the relative range of mean wait over the three runs of B1 and
over the three runs of A4-middle-60 on seed 1, the larger of the two (§8.6).

**Choosing the target level, then `T_stable` (S-F).** The same rule picks `L*` among the
stage 1 settings and `T_stable` among the stage 2 settings:
- For each setting, compute each workload's ratio of mean wait to B1's, and take the
  geometric mean over the 12 workloads. Every pattern then counts the same, whatever its
  wait scale.
- The lowest score wins.
- If several settings score within the noise band of the lowest, take the one with the
  fewest guard failures (§8.6: size class +25%, utilization −1 point, Jain −0.05, all
  against B1). After that, take the looser level, or the longer `T_stable`: fewer spells,
  closer to the baseline.
- **"Within the noise band"** (fixed before the stage 1 runs): a setting's score is above the
  lowest by no more than the mean of the four per-pattern bands, relative to the lowest.
  This is conservative, since the score averages 12 workloads.
- **Flags** (risk R14): a setting is flagged on a pattern if it never fires there (no spell
  on any seed), or if it keeps a class favored for more than half the measured days on
  average.
- `evaluation/select.py` writes the scores, ties, flags and choice to
  `results/phase4/selection.json`. When the user overrides the rule, the stage's `chosen`
  in `config/evaluation_setup.yaml` is carried forward and recorded next to the rule's
  choice, with its reason.

**Stage 1 result (task 4.5, 2026-11-28).** `L*` = **tight**, chosen on request over the
rule's choice, loose.

| Pattern | Noise band | B1 runs (mean wait, min) | A4-middle-60 runs |
|---|---|---|---|
| nat | 0.69 | 35.6, 45.1, 26.6 | 49.7, 25.4, 55.2 |
| acct | 0.28 | 119.5, 106.2, 140.8 | 118.4, 103.4, 108.1 |
| alt | 0.23 | 123.5, 98.0, 106.0 | 89.7, 97.6, 85.4 |
| over | 0.22 | 162.2, 166.4, 171.4 | 130.8, 156.0, 164.5 |

The mean band is 0.36, wider than the gaps between the levels:

| Level | Score | nat / acct / alt / over | Below B1 | Beyond noise | Spells per day, medium / large | Time favored | Guard failures (of 60) |
|---|---|---|---|---|---|---|---|
| tight | **0.87** | 0.92 / 0.81 / 0.91 / 0.83 | 8 of 12 | better on 2, worse on 0 | 2.2–5.8 / 1.0–1.8 | 17–30% | 18 |
| middle | 1.02 | 1.18 / 1.00 / 0.96 / 0.93 | 7 of 12 | better on 1, worse on 1 | 1.8–5.7 / 0–0.5 | 9–24% | 18 |
| loose | 1.07 | 1.16 / 0.94 / 1.25 / 0.98 | 6 of 12 | better on 0, worse on 1 | 0.5–3.8 / 0 | 2–15% | 13 |

- **The rule:** all three scores lie within 0.36 of the lowest, so all three tie. Loose has
  the fewest guard failures, so the rule picks loose. No level is flagged.
- **Why tight instead:**
  - It has the lowest score, and it is the only level that beats B1 beyond noise:
    `D-acct-s1` 0.57 and `D-over-s1` 0.60. It is worse beyond noise nowhere.
  - On seeds 1–2, where it fired 5–22 times in the two days, it was below B1 on all eight
    workloads. On seed 3 it fired 0–7 times, and every level was above B1 on at least 3 of
    the 4 seed-3 workloads, including runs with no spell. Seed 3's queues barely form: B1's
    mean waits there are 4–15 min, against 36–645 min on seeds 1–2, so a few minutes'
    difference gives ratios of 1.2–2.0. Those ratios are noise on small waits, not an
    effect of the boost.
  - Loose fires about twice a day, never for large, and has no spell on 5 of the 12
    workloads. Stage 2's stabilization periods only matter after a spell, so at loose they
    would barely differ.
  - The guard counts are mostly noise. The 25% class limit is under the noise band, and runs
    that never fired fail guards too (loose on `D-alt-s3`: no spell, 4 failures, ratio 2.03).
    Loose's lower count mostly reflects that it seldom fires.
- **Cost:** boosting medium pushes large jobs back. Tight fails the large-class guard on 8
  of the 12 workloads, and Jain on 5.
- **Not checked:** B1 runs without the policy hook, and every A4 run has it ticking every
  600 s. Task 2.4 only showed that the hook switched off matches the unpatched image. On the
  seed-1 repeats, A4-middle-60 averaged below B1 on 3 of 4 patterns, so there is no sign the
  hook alone raises waits, but no run has measured it.

**Stage 2 result (task 4.6, 2026-11-28).** `T_stable` = **120 min**, chosen on request over
the rule's choice, 240 min. All 12 workloads; the 60 min runs are stage 1's; the noise
bands are stage 1's (mean 0.36). Class columns are geometric means of the class's mean-wait
ratio to B1 over the 12 workloads.

| `T_stable` | Score | Seeds 1–2 | Seed 3 | Beyond noise | Time favored | Small | Medium | Large | Guard failures (of 60) |
|---|---|---|---|---|---|---|---|---|---|
| 0 | 0.97 | 0.93 | 1.04 | better on 0, worse on 1 | 14–48% | ×1.25 | ×0.66 | ×1.39 | 16 |
| 30 | 0.87 | 0.81 | 1.00 | better on 1, worse on 0 | 19–39% | ×0.98 | ×0.69 | ×1.40 | 14 |
| 60 | 0.87 | **0.76** | 1.12 | better on 2, worse on 0 | 17–30% | ×1.00 | ×0.76 | ×1.48 | 18 |
| 120 | **0.85** | 0.78 | 1.03 | better on 3, worse on 0 | 13–21% | ×0.86 | ×0.75 | ×1.33 | 14 |
| 240 | 0.93 | 0.89 | 1.02 | better on 1, worse on 0 | 7–13% | ×0.97 | ×0.85 | ×1.24 | 13 |
| 480 | 1.00 | 0.89 | 1.28 | better on 2, worse on 2 | 6–8% | ×0.99 | ×1.08 | ×1.25 | 17 |

- **The rule:** all six scores lie within 0.18 of the lowest, inside the 0.36 band, so all
  six tie. 240 min has the fewest guard failures, so the rule picks it. No period is
  flagged; the closest is `T_stable = 0` on `acct`, favored 48% of the measured days.
- **Why 120 min instead:**
  - It has the lowest score, and beats B1 beyond noise on the most workloads: `D-acct-s1`
    0.49, `D-alt-s1` 0.61 and `D-over-s1` 0.56. It is worse beyond noise nowhere.
  - The tie-break turned on a single guard failure (13 against 14), within noise.
- **The trade-off:** a longer period means fewer spells. 240 min favors a class about half
  as often as 120. It helps medium jobs less (×0.85 against ×0.75) and costs large jobs a
  little less (×1.24 against ×1.33).
- **Both ends do worse.** With `T_stable = 0` spells run back to back and small jobs wait a
  quarter longer (×1.25). At 480 min the boost is rare enough that medium jobs gain nothing
  overall (×1.08).
- **Seed 3 is noise again:** every period is near 1.0 there. 480's 1.28 comes mostly from
  `D-alt-s3` (1.63 on an 11 min B1 wait).

**Setup result (task 4.7, 2026-11-28).** The chosen setting is A4-tight-120: tight
targets, a 60-minute spell, then 120 minutes on B1. Its scores, beats beyond noise and
guards are in the stage results above and in `fig_scores.png` and `fig_ratios.png`. This part
covers what the spells do (`results/phase4/favored.json`, `fig_targeted.png`,
`fig_timeline.png`), on the 12 workloads' measured days, against the same jobs under B1.

Jobs waiting when a spell began, mean wait against the same jobs under B1:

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

For A4-tight-120:
- **Medium spells help the jobs they target.** 4,265 medium jobs were waiting when a medium
  spell began. They waited 14.0 h on average against 20.2 h under B1 (×0.70): 3,330 waited
  less, 931 more, 26,200 job-hours saved net. Every setting cuts these waits (×0.58–0.91),
  most at short stabilization periods.
- **Other jobs pay part of it.** The 16,719 other jobs waiting when a medium spell began
  waited ×1.05 (12,100 job-hours lost net), so medium spells net about 14,100 job-hours.
- **Large spells do not help large jobs.** The 385 large jobs waiting when a large spell
  began waited 30.4 h against 24.0 h (×1.27; 138 less, 246 more), and the same holds at every
  setting (×1.18–1.66). Large jobs lose more to the frequent medium spells (3.2 a day against
  1.0 large) than their own 60-minute spells give back. A large job also needs many nodes at
  once, which a short spell seldom frees.
- **A spell does not bring its class back under target.** The median wait of waiting medium
  jobs was 342 min at the trigger (target 120) and 327 min at the return. It was lower at the
  return after 49% of spells, and under the target after 7%. 75% of medium spells began at
  the first armed tick after a stabilization period, so the trigger was still holding.
  Under a standing queue the policy runs a cycle: 60 minutes favored, 120 on B1, and 10
  more to trigger again (190 minutes; 19 of 25 cycles on `D-over-s1`). Over all settings, 4–13% of medium spells end under target and 70–80%
  start at the first chance.
- **Stabilizing:** jobs whose wait was mostly in a stabilization period waited ×0.82 of their
  B1 waits (51,660 jobs), so there is no sign that a spell's backlog lands there. This
  grouping, by share of wait, also leans toward short waits. Jobs mostly in armed time:
  ×1.05.
- **Time:** on the measured days, medium was favored 13% of the time and large 4%; 35% was
  stabilizing and 48% armed.
- **Floods hold the trigger off.** In `D-alt`'s small-short flood blocks, medium waits stay at
  2–4 times the target with no spell, because medium jobs are under 10% of the queue.
- **The share-of-wait grouping overstates the gain.** Medium jobs whose wait was mostly in a
  medium spell show ×0.07 at 120 (×0.07–0.60 over the settings).

In short: the medium boost does what it is meant to for the jobs it targets, partly at other
jobs' cost; the large boost does not. Over all jobs, mean wait is below B1's on seeds 1–2
(×0.78) but within the noise band, and large jobs wait ×1.33. Not settled: whether the hook
alone shifts waits (stage 1 result), and seed 3's calm days.

This is a setup result, tuned on these workloads. The test is §9.8.

### 9.7 Outputs

- `config/scenarios.yaml`: a `D` section; `workloads/build.py` builds it.
- `config/weights.yaml` → `config/priority/B1M.*`, `B1L.*`.
- `config/triggers_A4.yaml`: state map, candidates, class gate, the three target levels,
  `T_active`, `T_stable`. No percentile tables.
- `config/evaluation_setup.yaml`: workloads, policies, repeats, metric and guard settings.
  `config/evaluation.yaml` stays as it is, so Phase 3 can still be reproduced.
- `results/phase4/`: `metrics.csv`, `selection.json` (scores, the rule's choice and the chosen
  setting in each stage), `favored.json` (`evaluation/favored.py --config
  config/evaluation_setup.yaml`), and `fig_scores.png`, `fig_ratios.png`, `fig_targeted.png`,
  `fig_timeline.png` (`evaluation/figures_setup.py`); raw runs under `results/phase4/runs/`
  (gitignored).

### 9.8 Five-day tests

Specified in §10 (task 5.1). The outline written here before Phase 4 listed C0 as a
reference; C0 is not run (requested 2026-11-28, §10.3).

### 9.9 Open questions

S-B, S-C and S-G answered 2026-11-27; the defaults for S-A, S-D, S-E and S-F approved the same
day. S-D then changed after task 4.2: two measured days and a lead-out, then a warm start.

| # | Question | Default |
|---|---|---|
| S-A | The bar: B1 (the baseline A4 returns to), or the better of B1 and C0 as in §8.2 | B1. C0 was to be run as a reference; it is not run in the setup (requested 2026-11-28). |
| S-B | Trigger signal from the queue | **Answered 2026-11-27:** the median wait of each class's waiting jobs against a target per class (§9.3) |
| S-C | Strength of the favored states: strict (favored class always first), soft (about one typical fair-share gap, about 2,000 points), or in between | **Answered 2026-11-27:** in between. `PriorityWeightQOS = 5000`, with only the favored class's QOS raised (§9.2) |
| S-D | Warm start, lead-in, measured length and lead-out | **Answered 2026-11-27:** 12 h lead-in (default kept); two measured days and a 24 h lead-out, both requested after task 4.2 first built one-day workloads; a warm start, requested after the 4.3 check found the cluster still filling, and judged across seeds against a 7-day lead-in after its single-run check failed (§9.4) |
| S-E | Favored spell and the stabilization periods tried | `T_active` 60 min for both states; `T_stable` ∈ {0, 30, 60, 120, 240, 480} min. Stage 2 (2026-11-28): 120 min chosen on request over the rule's 240 (§9.6). |
| S-F | How the target level and `T_stable` are chosen, and the source split | In each stage, the lowest geometric-mean ratio of mean wait to B1 over the 12 evaluated setup workloads; ties broken by guards, then the looser level or longer period. Setup from weeks 1–12, tests from weeks 13–23. Stage 1 (2026-11-28): the rule picked loose; tight was chosen on request. Stage 2: the rule picked 240 min; 120 min was chosen on request (§9.6). |
| S-G | Target statistic, class gate and levels | **Answered 2026-11-27:** median wait of the class's waiting jobs. Class gate: a share of the queue, not a count (requested): 10% (confirmed), with the whole-queue gate of 20 kept. The three levels kept (medium / large): 2 / 6 h, 4 / 12 h, 8 / 24 h |

---

## 10. Five-day tests (Phase 5)

Phase 4 chose A4-tight-120 on two-day setup workloads from January to March. Phase 5 tests
it, without its large state, on five-day workloads from April to June, which no Phase 4
choice has seen. Approved 2026-11-28 (task 5.1): T-A and T-B answered, defaults kept for
T-C to T-G (§10.8).

### 10.1 What is tested

1. **Mean wait:** does the tested setting beat B1 beyond noise, by the §8.6 rules with B1 as
   the bar (§10.6)?
2. **Targeted jobs:** do the medium jobs waiting when a medium spell begins wait less than
   the same jobs under B1, as in the setup (×0.70 at A4-tight-120)?
3. **Cost:** how much do the other classes pay, large jobs above all (×1.33 in the setup)?

Two findings from the setup shape the test:
- Large spells did not help large jobs at any setting (×1.18–1.66). Only the medium-only
  variant, A4M-tight-120, is tested (T-A, requested).
- B1 runs without the policy hook, and A4 with it, and the hook's own effect has not been
  measured. The bar stays plain B1, with no hook-on control (T-B, requested); this is a
  limitation of the result. In the setup's seed-1 repeats, A4-middle-60 averaged below B1 on
  3 of 4 patterns, so there is no sign that the hook raises waits.

### 10.2 Test workloads (`T`)

Built like the setup workloads (§9.4), with five measured days.

| Item | Setting |
|---|---|
| Source weeks | Weeks 13–23 (April 1 to June 16), without `N` (week 20), as `X` and `Y` left out `K` and `N`. No setup week is used. |
| Start | The warm start at noon on a Sunday, a 12 h natural lead-in, then five measured days from Monday 00:00 to Saturday 00:00, then a 24 h natural lead-out. |
| Load | `ρ*` = 0.95. `T-nat` and `T-over` are thinned over the five measured days as one window, as in §9.4; each `T-shift` day is thinned on its own day, since each has its own pattern. |
| Seeds | 1–3. The warm start, lead-in and lead-out depend on the seed only, so the kinds of a seed share them. |

| Kind | Measured days |
|---|---|
| `T-nat` | Five natural days. |
| `T-shift` | One pattern a day, from the evaluated setup patterns: natural, one-account (`acct`), alternating blocks (`alt`: 6 h blocks of a small-short flood and of large jobs on a 60% natural base), overlapping bursts (`over`: 1–3 h bursts of one size class on a 60% base), natural. |
| `T-over` | The `over` pattern for all five days: a 60% natural base and about 60 bursts of 1–3 h, one size class each (small, medium, large in turn), each adding 40%. |

**Built (task 5.2, 2026-11-28).** `config/scenarios.yaml` section `T`; `workloads/build.py`
builds `T-<kind>-s<seed>` (`results/workloads/T_days.csv`, `T_bursts.csv`). Rebuilt D
workloads are byte-identical to the ones the setup ran.

| Kind | Measured jobs | Whole workload | Measured load (CPU / memory) | Per-day load (larger resource) |
|---|---|---|---|---|
| `T-nat` | 16,182–19,430 | 21,301–24,935 | 0.77–0.94 / 0.95 | 0.77–1.20 |
| `T-shift` | 32,752–36,726 | 38,565–42,231 | 0.77–0.89 / 0.89–0.93 | 0.83–0.99 |
| `T-over` | 15,559–19,351 | 21,064–24,470 | 0.74–0.77 / 0.89–0.93 | 0.76–1.12 |

- **Warm start:** 259–317 running jobs at time 0, at 0.95 of memory; lead-in 1,212–1,712
  jobs and lead-out 3,526–3,867, the same for every kind of a seed.
- **`T-shift`:** every job's segment carries its day and that day's pattern, `day<d>:<key>`
  or `day<d>:<key>:base` / `:burstNN:<name>`. The `alt` day (18,240–19,689 jobs, most of
  them in the two flood blocks) holds over half the measured jobs. On the `acct` day the
  top account supplies half the load in its binding resource (0.50–0.51). On seed 3 that
  resource is CPU, so its memory share is 0.37.
- **Bursts:** `T-over` has 60 bursts per seed, 20 of each class; `T-shift` has 16, numbered
  across its days (4 blocks on the `alt` day, 12 bursts on the `over` day). As in `D-over`,
  a large burst can carry almost nothing (memory load 0.00–0.69 against 0.38).
- **Uneven natural days:** `T-nat`'s days run 0.77–1.20 of target, because the five days are
  thinned as one window (as `D-nat`'s two, §9.4).

### 10.3 Policies

| Id | Kind | Setting |
|---|---|---|
| B1 | static | **The bar** (T-B): B1 as a site would run it, without the hook. |
| A4M-tight-120 | adaptive | The setup's choice (§9.6) with the large state removed: tight medium target (2 h), 60-minute medium spells, 120 minutes on B1 after each. Only medium is ever favored (T-A). |

A4-tight-120 with its large state is not run (T-A), and neither is C0 (requested
2026-11-28; T-C).

**Built (task 5.3, 2026-11-28).** A4M-tight-120 is an override of `config/triggers_A4.yaml`
in `config/evaluation_test.yaml`: `candidates: [medium]`, `state_config: {base: B1, medium:
B1M}`, the tight level and `stable_s` 7200. `sim/prepare_run.py` gives a run the level's
targets for its own candidates only, so A4M gets the medium target (2 h) alone and the full
A4 still gets both. Slice check (`sim/phase5_checks.py`, `results/phase5/a4m_slice_check.json`),
the first 36 h of `T-shift-s1` under A4M: passed.
- 1,117 ticks logged on both sides, no command failure, 4 switches asked and applied, replay
  exact, run check clean.
- Only base and medium states. Two 60-minute medium spells, both in the lead-in, at 5.25 h
  and 8.75 h; the medium median wait was 135 and 195 min at the triggers and 121 and 168 min
  at the returns.
- No spell on the natural day or the first half of the one-account day: medium waits stayed
  under 2 h there. Over the 36 h, 6% of ticks were favored, 11% stabilizing, 83% armed.

### 10.4 Runs

| Runs | Count |
|---|---|
| B1 and A4M-tight-120 on the 9 workloads | 18 |
| Repeats: B1 and A4M-tight-120 on seed 1 of each kind, two more runs each | 12 |
| Total | 30 |

- **Batches:** as in §9.5. The runs of a workload run together, the repeat runs in the same
  batch.
- **Pilot:** the runs of `T-shift-s1` go first. They measure real time and memory per run and
  set how many run at once. Pilot runs that pass count as matrix runs.
- **Pilot run** (2026-11-28): the six runs of `T-shift-s1` ran at once and all passed at the
  first attempt. The three A4M runs passed the adaptive checks, with 8, 12 and 13 medium
  spells and no tick in the large state. Per run: 100–114 min real time, 1.82–1.86 GB peak
  memory, 251–254 MB disk, and under half a core (mean CPU 29–40%). `T-shift` has about
  twice the measured jobs of `T-nat` and `T-over`, so these are the heaviest runs. Mean wait
  on this one workload, before the §10.6 analysis: B1 45–53 min (relative range 0.17), A4M
  41–65 min (0.43), so `T-shift`'s noise band is 0.43. Medium jobs waited 41–64 min under A4M
  against 95–118 min under B1.
- **Parallel runs:** twelve at a time, as in Phase 4. At `T-shift`'s peak that is about
  22 GB of the host's 62 GB and under 5 of its 32 cores.
- **Test runs** (2026-11-29): all 30 runs passed at the first attempt; the 24 after the pilot
  ran twelve at a time in 4 h 8 min. Real time per run: `T-nat` 83–95 min, `T-over` 87–103,
  `T-shift` 100–149 (`T-shift-s3`, the largest, 143–149). Peak memory 1.1–2.0 GB, disk
  148–272 MB. All 15 A4M runs passed the adaptive checks, with 6–20 medium spells each and no
  tick in the large state. Metrics: `results/phase5/metrics.csv`.
- **Checks and reruns:** §8.4, as in Phase 4. A4M runs must also pass the adaptive checks:
  every tick logged on both sides, every switch applied, replay exact, and no large spell.

### 10.5 Metrics

- **Regular metrics:** those of §9.6, on the measured days' jobs only, with cluster state over
  the measured 120 h. Also per measured day, so `T-shift`'s days can be read one by one.
- **Targeted jobs:** §9.6's groups. The jobs already waiting when a spell began are the main
  measure (§9.6, task 4.7); the share-of-wait groups are reported too.
- **Adaptation:** spells per day, phase shares, `w_c` at trigger and return, first-chance
  starts.
- **Noise band:** per kind, the larger relative range of mean wait over the three runs of B1
  and of A4M-tight-120 on seed 1 (T-G, adapted to the policies that run).

### 10.6 Pass rules (fixed before the runs)

**Effective on a kind.** A4M-tight-120 is effective on a kind when, on every judged seed (at
least two):
1. its mean wait is below B1's by more than the kind's noise band; and
2. the §8.6 guards hold against B1 on the same workload: no size class's mean wait more than
   25% higher, utilization at most 1 point lower, Jain's index at most 0.05 lower.

**Judged seeds (T-E).** A workload where B1's mean wait is under 30 minutes is reported but
not judged. In the setup, seed 3's B1 waits were 4–15 minutes, so a few minutes' difference
read as a ratio of 1.2–2.0.

**Answer:**
- **Yes:** effective on `T-shift` and `T-over`, and on `T-nat` within the noise band of B1 or
  better, with the guards holding.
- **Partly:** effective on only one of `T-shift` and `T-over`, or on both but worse than B1
  on `T-nat`.
- **No:** otherwise.

**Also reported, not part of the answer:**
- per kind, the geometric-mean ratio of mean wait to B1, and how many seeds beat it beyond
  noise;
- the targeted jobs (§10.5), against B1;
- large jobs' waits, the cost the setup found.

**Result (task 5.6; `results/phase5/comparison.json`, `favored.json`, `fig_*.png`). The answer
is no:** A4M-tight-120 is effective on neither `T-shift` nor `T-over`.

| Workload | B1 mean wait (min) | A4M (min) | A4M / B1 | Judged | Guards failing |
|---|---|---|---|---|---|
| `T-nat-s1` | 14.6 | 23.4 | 1.60 | calm | small, Jain |
| `T-nat-s2` | 23.5 | 54.9 | 2.34 | calm | small, large, utilization, Jain |
| `T-nat-s3` | 56.5 | 64.5 | 1.14 | yes | large, Jain |
| `T-shift-s1` | 46.7 | 60.1 | 1.29 | yes | small |
| `T-shift-s2` | 63.7 | 37.3 | 0.59 | yes | none |
| `T-shift-s3` | 280.3 | 232.5 | 0.83 | yes | none |
| `T-over-s1` | 110.8 | 118.2 | 1.07 | yes | large |
| `T-over-s2` | 101.2 | 117.5 | 1.16 | yes | small, large, Jain |
| `T-over-s3` | 92.3 | 107.3 | 1.16 | yes | small |

- **Noise bands:** `T-nat` 1.01, `T-shift` 0.43, `T-over` 0.09. `T-nat`'s comes from B1's
  seed-1 runs (14.6, 46.4 and 52.8 min).
- **`T-shift`: not effective.** A4M is below B1 on seeds 2 and 3, but by less than the band
  (0.59 is 41% below against a band of 43%), and above it on seed 1, where small jobs' guard
  fails.
- **`T-over`: not effective.** A4M is above B1 on all three seeds, beyond the band on seeds 2
  and 3, and a class guard fails on every seed.
- **`T-nat`: not judged.** B1's matrix runs on seeds 1 and 2 are calm, which leaves one
  judged seed. Read on the mean of B1's three seed-1 runs (38 min) instead, seed 1 is judged
  and `T-nat` fails its guards on both judged seeds; the answer is no either way.
- **Also reported.** Geometric-mean ratio to B1: `T-nat` 1.62, `T-shift` 0.85, `T-over`
  1.13. By size class (geometric means over the three seeds), small ×2.14 / ×0.86 / ×1.25,
  medium ×0.76 / ×0.41 / ×0.49, large ×1.56 / ×1.07 / ×1.39 (`T-nat` / `T-shift` / `T-over`).
  No seed beats B1 beyond noise. Guards fail on 7 of 9 workloads: small on 5, large on 4,
  Jain on 4, utilization on 1.
- **Targeted jobs** (jobs waiting when a medium spell began, against the same jobs under B1):
  medium ×0.48 (2,493 jobs, 14,300 job-hours net saved; the setup ×0.70); the other jobs
  ×1.30 (11,828 jobs, 24,100 net lost; the setup ×1.05). By kind, medium / others: `T-nat`
  ×0.69 / ×1.83, `T-shift` ×0.39 / ×0.72, `T-over` ×0.45 / ×1.58. The share-of-wait grouping
  puts medium jobs at ×0.06.
- **Adaptation:** 80 medium spells on the measured days, 1.8 a day (`T-nat` 2.3, `T-shift`
  0.9, `T-over` 2.1); medium favored 7% of the time, stabilizing 14%, armed 78%. The median
  medium wait was 156 min at the trigger and 205 min at the return; 22% of spells ended below
  target, and 34% began at the first chance.
- **`T-shift` day by day** (A4M / B1, seeds 1 / 2 / 3): Monday nat ×0.97 / ×0.89 / ×0.89,
  Tuesday acct ×6.75 / ×0.08 / ×1.04, Wednesday alt ×1.10 / ×0.68 / ×0.85, Thursday over
  ×0.62 / ×0.83 / ×0.75, Friday nat ×0.23 / ×0.31 / ×0.56. The one-account day swings either
  way; on the last two days A4M is below B1 on every seed.

### 10.7 Outputs

- `config/scenarios.yaml`: a `T` section; `workloads/build.py` builds it;
  `results/workloads/T_days.csv`, `T_bursts.csv`.
- `config/evaluation_test.yaml`: workloads, policies (A4M as an override of
  `config/triggers_A4.yaml`), repeats, metric and guard settings, the calm-workload limit.
- `sim/phase5_checks.py` → `results/phase5/a4m_slice_check.json` (task 5.3).
- `results/phase5/`: `metrics.csv`, `comparison.json` (the answer), `favored.json`, figures;
  raw runs under `results/phase5/runs/` (gitignored).
- `evaluation/verdict.py` → `comparison.json`; `evaluation/favored.py --config
  config/evaluation_test.yaml` → `favored.json`; `evaluation/figures_test.py` → `fig_mean_wait.png`,
  `fig_ratios.png`, `fig_targeted.png`, `fig_shift_days.png` (task 5.6).
- `REPORT.md`: the revised strategy, its setup and its tests (task 5.7).

### 10.8 Open questions

| # | Question | Default |
|---|---|---|
| T-A | Which A4 settings are tested | **Answered 2026-11-28:** A4M-tight-120 only, the setup's choice without the large state. (Proposed: A4-tight-120 and A4M-tight-120.) |
| T-B | The bar | **Answered 2026-11-28:** plain B1 only, with no hook-on control; the hook's effect stays unmeasured (§10.1). (Proposed: B1 with the hook on and never switching, plus plain B1.) |
| T-C | C0 | Not run (requested 2026-11-28 for the setup; kept for the tests) |
| T-D | Kinds and length | `T-nat`, `T-shift`, `T-over` × 3 seeds; five measured days, Monday to Friday; warm start, 12 h lead-in, 24 h lead-out; weeks 13–23 without `N` |
| T-E | Calm workloads | Not judged when B1's mean wait is under 30 minutes; a kind needs at least two judged seeds |
| T-F | Pass rule | §8.6 with B1 as the bar: beyond noise on every judged seed, guards holding. The per-kind geometric mean and the targeted jobs are reported, not judged. |
| T-G | Noise band | Three runs each of the bar and the tested setting (B1 and A4M-tight-120) on seed 1 of each kind, in the same batch |

T-C to T-G: defaults kept (2026-11-28).

---

## 11. Selective reservations against starvation (Phase 6)

*Approved 2026-12-05 (task 6.1), requested after Phase 5. Open questions (§11.11): R-C, R-E and
R-G answered, R-A in part; defaults kept for the rest. There is no comparison with the methods
of earlier phases (requested): selective reservations are compared with wait-time weights
only. In the tests, B1 (the base weights) is also run and compared as a baseline (requested
2026-12-06, §11.9). Drafting paused the same day while the cluster and workloads were reworked (requested),
and resumed on the new cluster (§11.2).*

### 11.1 Goal and question

The user's request:
1. minimize job starvation in each job class;
2. use the adaptive mechanism (§7) to change how the queue behaves;
3. find a strategy that does better than wait-time weights;
4. start from selective reservations.

This widens the scope of §1. Besides priorities, the backfill scheduler's reservation rule
now changes, and so do the priorities of single waiting jobs. Node selection and job requests
stay as they are.

**Question for Phase 6.** A controller can give backfill reservations, and the front of the
queue, only to jobs that are starving by their class's measure. Compared with the best
wait-time weights, can it shorten the longest waits in each size class without raising any
class's mean wait past the guards?

### 11.2 Cluster and workloads

Both were reworked on request before this phase's runs. The decisions and their checks are in
`PROGRESS.md`; this section summarizes them.

**Cluster `htc32`** (`config/clusters.yaml`). A 1/32 copy of the trace's htc nodes, where 99.6%
of its jobs ran: 6 nodes of 64 cores and 284,000 MB, and 2 nodes of 112 cores and 574,000 MB,
in one partition. That is 608 cores and 2,852,000 MB, 1/30.5 of the htc nodes' capacity. Node
sizes are inferred from the largest allocation each source host held; the trace gives no
hardware. `sim/prepare_run.py --cluster htc32` renders it.

**Job classes** (`config/classes_htc.yaml`). Scaled to the cluster on request: the size bounds
are fractions of the common 64-core, 284,000 MB node, as §4's are of the old node.
- **Small:** at most 1/16 of it, 4 cores and 17,750 MB.
- **Medium:** at most 1/4, 16 cores and 71,000 MB.
- **Large:** anything bigger, up to the largest node (112 cores, 574,000 MB). A large job bigger
  than a 64-core node fits only on the two 112-core nodes.
- **Time classes:** as in §4.

The first `htc32` classes kept §4's bounds in absolute terms, which are only 1/32 and 1/8 of
this node. With the scaled bounds, small jobs dominate: a median of 95% of a two-day window's
jobs, with medium 3.5% and large 0.4%. In most windows the large class is 90–99% one account's
jobs of 72,000 MB and 12 cores that run about 36 s, just over the medium bound, so the windows
below were picked for large jobs that do real work.

**Replay workloads `R`** (`workloads/replay.py`, `config/replay.yaml`). A two-day stretch of
the trace, in its own order, from the real start of a 12 h lead-in:
- **Warm start:** the jobs running at that instant, submitted at time 0 with their remaining
  run time and limit.
- **Backlog:** the jobs then waiting, submitted 60 s later.
- **Then:** the lead-in, two measured days and a 24 h lead-out, at real submit times.
- **Jobs:** htc and flash jobs that fit one node. Each is kept with probability 1/28, by a
  seeded draw on its own trace job id.
- **Load:** 1/28 is 1.09 times the trace's own load on this cluster, for a little more
  pressure (requested). Over weeks 1–24 it averages about 0.88 of the cluster.

| Window | Measured days | Jobs per seed (measured) | Measured jobs: small / medium / large | CPU load: warm start / lead-in / day 1 / day 2 / lead-out |
|---|---|---|---|---|
| `R-0303` | Sun 3 – Mon 4 Mar 2024 | 23.3k–23.7k (4.5k–4.7k) | 78 / 19–20 / 2.2–2.7% | 0.86–1.03 / 0.53–0.73 / 0.44–0.46 / 0.97–1.14 / 0.68–0.82 |

Seeds 1–3 are built. Memory loads are mostly lower than the CPU loads. The tests ran on the
week-long window `R-0405` (Fri 5 – Thu 11 April 2024); `R-0123` (Tue 23 – Mon 29 January
2024), chosen in task 6.7 in its place, has no runs (§11.9).
- **Why `R-0303`:** of 152 two-day windows scanned, it is the only one with at
  least 60 large and 100 medium jobs at 1 in 28 where neither class is over 70% one account and
  the large jobs do real work. Its large jobs (about 100–120 measured per seed) run for a median
  0.8–0.9 h, but two accounts send 95–97% of them, about half each (account017 and account098):
  20 cores, 120 h limits, about 1 h runs. The trace window has large jobs from 11 accounts;
  thinning to 1 in 28 leaves the others with one to five jobs. It has the lowest overall account concentration of the candidates (top
  account 25%) and two jobs that need a 112-core node. Its first measured day is a quiet
  Sunday. Its lead-out falls in week 9's flood of short jobs (17.6k–17.9k jobs in 24 h).
- **Other windows:** `R-0122`, `R-0229` and `R-0320` were built along the way and removed on
  request (2026-12-05). `R-0303` is the only window of the initial test.

### 11.3 Starvation under B1 on `htc32`

B1 is the base that both the bar (§11.5) and the strategy (§11.6) start from. It is not run
in the initial test; in the tests it is the baseline (§11.9, requested 2026-12-06). As background for the design, here is the whole of `R-0303-s1` under B1
(`results/replay/R-0303-s1_slice_check_84h.json`: 23,606 jobs, every check passes; CPUs 0.74
and memory 0.68 allocated over the 84 h of submissions, 0.64 and 0.59 over the two measured
days), for the measured jobs:

| B1, `R-0303-s1` | small | medium | large |
|---|---|---|---|
| Jobs | 3,645 | 920 | 107 |
| Mean wait | 0.22 h | 0.35 h | 7.6 h |
| 99th percentile | 5.0 h | 6.0 h | 20.2 h |
| Tail wait (§11.4) | 5.6 h | 6.6 h | 20.2 h |
| Longest wait | 7.7 h | 7.6 h | 20.4 h |
| Share waiting over 4 h / over 8 h | 1.8% / 0% | 3.2% / 0% | 52% / 45% |
| Jain over accounts with 5 or more jobs | 0.12 (22 accounts) | 0.63 (7) | 0.72 (2) |
| The same jobs' real waits: mean / 99th percentile | 0.19 / 3.7 h | 0.25 / 7.1 h | 8.0 / 30.7 h |

- **Close to the real cluster.** The measured jobs wait 0.41 h on average, against 0.38 h in
  the trace. The large jobs starved in reality too.
- **By account (§11.4):**
  - **Large:** account098's jobs wait 10.8 h on average, and 45 of its 59 wait over 4 h.
    account017's wait 4.0 h, with 11 of 45 over 4 h. Both send 20-core jobs with 120 h limits;
    account098's use about 80 GB, account017's about 4 GB.
  - **Small:** 50 of account001's 56 small jobs wait over 4 h (4.4 h on average), while the
    class's biggest account, account026 (a third of the small jobs), waits 0.26 h. That is
    what brings the small class's Jain down to 0.12. account001 is a single user, third in the
    window by core-hours.
  - **Medium:** account067, with half the medium jobs, has 18 of the 29 that wait over 4 h, and
    account079 has 11 of its 26.
- **When.** Almost every measured job that waits over 4 h was submitted on Monday between 17:00
  and 24:00 UTC. They have long limits (median 36 h): `sm-long`, `lg-long`, `med-long`, and
  `med-short`.
- **The earlier cluster.** On the earlier 16-node cluster, large jobs waited up to 163 h. About
  half of those that waited over 48 h needed a whole 128 GB node (32 cores, or 120 GB or
  more), which smaller jobs kept occupied. On `htc32` such jobs share a 284 GB node.

### 11.4 Starvation measures

Per size class (small, medium, large: the three QOS), over a run's measured jobs:

| Measure | Definition | Role |
|---|---|---|
| Tail wait `S_c` | The mean wait of the class's longest-waiting 1% of jobs, and at least 5 jobs | Judged |
| 99th percentile, longest wait | Of the class's waits | Reported |
| Starved jobs | Jobs that wait over 4 h (the promotion threshold, §11.6), and over 8 h | Reported |
| Mean wait by class, utilization, Jain | As in §10.5; utilization weighted by node size | Guards (§11.9) |
| Every class by account | Below | Reported |
| Promotions | §11.6; SR runs only, also by account | Reported |

**Why the top 1%.** It follows the jobs that starve, not the typical job, and it is steadier
than the single longest wait. The large class has about 110 measured jobs per seed in `R-0303`,
so its tail rests on the minimum of 5 jobs, and its noise is measured (§11.8).

**Calm classes.** A class on a workload is judged only when the reference's tail wait there is
at least 2 h.

**Every class by account (requested 2026-12-05).** Fairness is measured by account: fair share
gives every account an equal share, and Jain's index is taken over accounts. A class's
starvation can also be one or two accounts' story; in `R-0303`, two single-user accounts send
95–97% of the large jobs (§11.2). So each class is also reported per account:
- **Per account with jobs in the class:** jobs, mean wait, longest wait, jobs over 4 h and 8 h,
  and the account's share of the class's jobs and of its jobs over 4 h;
- **Per class:** Jain's index over accounts of the mean bounded slowdown, for accounts with at
  least 5 jobs in the class (the overall Jain of §10.5 needs 20 jobs per account);
- **Per class:** the share of its jobs over 4 h that come from its top account.

These are reported, not judged. In the comparisons, the bar's and SR-4's tables are set side by
side, so it shows which accounts gained and which paid.

### 11.5 The bar: wait-time weights (`W`)

In Slurm's multifactor priority, the usual cure for starvation is a stronger age factor. Three
static settings are tried. Each is B1 with only its two age keys changed:

| Setting | `PriorityWeightAge` | `PriorityMaxAge` | Points after 1 h / 4 h / 10 h / 24 h |
|---|---|---|---|
| B1 | 1,000 | 14 days | 3 / 12 / 30 / 71 |
| W1 | 10,000 | 24 h | 417 / 1,667 / 4,167 / 10,000 |
| W2 | 10,000 | 8 h | 1,250 / 5,000 / 10,000 / 10,000 |
| W3 | 20,000 | 4 h | 5,000 / 20,000 / 20,000 / 20,000 |

Fair share spans 0–10,000 points in every setting. Age closes that whole range after 24 h (W1),
8 h (W2) or 2 h (W3):
- **W1, mild.** Within `htc32`'s tail waits under B1 (5.6–20.2 h, §11.3), a job gains
  2,300–8,400 points: enough to pass a small fair-share gap early on, and most of the range
  only for the large class's longest waits.
- **W2, medium.** A job that has waited 8 h has gained the whole fair-share range.
- **W3, strong.** It keeps rising to twice the range at 4 h. A job that has waited 4 h is then
  ahead of every job that has waited less than 2 h, whatever their fair share, so beyond a few
  hours the queue is close to first come, first served. It is also the closest wait-time
  counterpart of SR-4 (§11.6), which moves a job to the front at 4 h. SR-4 differs in giving
  reservations to those jobs only.

The first ladder in this draft closed the range after 3 days, 1 day and 12 h. It was sized for
the earlier cluster's waits of days, and on `htc32` it would have left W1 close to B1
(rescaled on request, 2026-12-05).

The setting that does best in the initial test (§11.8), `W*`, is the bar (R-A). The B1 row
shows the base the three settings change. B1 is not run in the initial test; in the tests it is
the baseline (§11.9).

### 11.6 The strategy: selective reservations (`SR`)

**The idea.** Selective reservation comes from Srinivasan, Kettimuthu, Subramani and
Sadayappan, "Selective Reservation Strategies for Backfill Job Scheduling" (JSSPP 2002):
- backfill runs without reservations;
- a job gets a reservation only once it is starving, that is, once its expected slowdown
  passes a threshold;
- the threshold is either fixed, or set from the slowdowns its category has had lately.

Reservations then go only where they prevent starvation, and the rest of the queue packs
freely. The paper reports that this beats both conservative and aggressive (EASY)
backfilling. Here the threshold is on time waited rather than slowdown. Time limits run to 7
days while many jobs end within minutes, so a slowdown threshold would promote short jobs
almost at once and long ones almost never.

**In Slurm.** The pinned Slurm (23.02) supports this natively:
- `SchedulerParameters=bf_min_prio_reserve=<P>`. A job below priority `P` gets no backfill
  reservation. It also does not stop the main scheduler from starting the jobs behind it
  (`backfill.c`, `job_scheduler.c`).
- A job's priority can be set directly, as `scontrol update JobId=<id> Priority=<p>` does.
  Multifactor then leaves it fixed (`direct_set_prio`).
- `bf_min_age_reserve=<s>` instead withholds reservations by time waited, for every job alike.
  Per-QOS `MinPrioThreshold` does the same by priority, for one QOS.

**Policy SR-4.** The static part is B1's weights plus `bf_min_prio_reserve=1000000`. That is
above any B1 priority, whose maximum is 13,000. Every tick (600 s), the controller:
1. promotes each waiting medium job once it has waited 4 h, and each large job once it has
   waited 12 h (tuned, below), by setting its priority to 1,000,000 plus its minutes waited. Promoted jobs then lead the queue, oldest first. A job
   stays promoted until it starts;
2. re-sets the priority of every job promoted earlier, so the oldest stays first.

**Small jobs are never promoted** (`promote_classes: [medium, large]`, requested 2026-12-06).
They keep B1's order and never get a reservation. On the first test window, `R-0405` (§11.9),
SR-4 promoted 9–19k jobs a run on two seeds, almost all of them the small jobs of one heavy
account that fair-share was holding back. That undid fair-share for that account and pushed
the medium and large mean waits up 2–6 times. The initial test's SR-4 runs (§11.8) and the
`R-0405` runs promoted every class; the tests run SR-4 without small jobs.

**The large threshold is tuned** (requested 2026-12-06). Medium jobs stay at 4 h. Large jobs
wait longer before they are promoted: on `R-0303`, 34–54% of the large jobs wait past 4 h under
W2 and B1, so 4 h promotes a third to a half of them. A threshold per class is a table in
`promote_after_s` (`controller/policy.py`).
- **Candidates:** 8, 12 and 16 h for large (`SR-4L8`, `SR-4L12`, `SR-4L16`).
- **Workloads:** the initial test's `R-0303`, seeds 1–3, where `W*` was chosen. The test
  window is not used. W2's runs there (task 6.5) are the reference; 9 new runs
  (`config/evaluation_sr_tune.yaml`).
- **Pick (fixed before the runs):**
  - **Score:** as `W*` was chosen (§11.8): the geometric mean, over the judged pairs of
    workload and class, of `S_c` divided by W2's.
  - **Ties:** candidates within the initial test's mean noise band (31%) of the lowest score
    are tied. A tie goes to fewer guard failures against W2, then to the longer threshold
    (fewer promotions).
  - **Output:** `evaluation/tune_sr.py` → `results/phase6/tune_large.json`.
- **What follows:** the pick is SR-4's large threshold in the tests.

**Tuning result (2026-12-06; `results/phase6/tune_large.json`, `metrics_tune.csv`).**
- **Runs:** all 9 passed their checks. The first check of each crashed on a bug in the
  controller replay (a tick with no job past the threshold), which was fixed and the checks
  re-run; the simulations were not repeated.
- **Promotions:** none of a small job. Per run: 8 h 51–85, 12 h 30–62, 16 h 10–26.

| Tail wait, h (seeds 1 / 2 / 3) | small | medium | large | Score | Guard failures |
|---|---|---|---|---|---|
| W2 (the bar) | 8.9 / 8.1 / 3.1 | 6.8 / 4.3 / 5.4 | 20.2 / 11.1 / 36.4 | 1.00 | — |
| large at 8 h | 0.9 / 0.6 / 1.0 | 8.2 / 2.9 / 4.2 | 15.2 / 51.3 / 37.5 | 0.56 | 3 |
| large at 12 h | 0.5 / 0.8 / 1.0 | 4.1 / 2.2 / 4.6 | 17.2 / 21.6 / 18.9 | 0.42 | 3 |
| large at 16 h | 0.6 / 0.4 / 1.1 | 3.9 / 2.9 / 4.5 | 17.9 / 55.8 / 27.2 | 0.48 | 3 |

- **Geometric-mean ratios to W2** (small / medium / large): 8 h 0.13 / 0.86 / 1.53;
  12 h 0.12 / 0.64 / 0.95; 16 h 0.11 / 0.68 / 1.49.
- **Guard failures are the same for every candidate:** large mean wait and Jain on seed 2, Jain on
  seed 3. Large mean waits are 290–505 minutes against W2's 186–440, and Jain is 0.15–0.29 against
  0.19–0.42. More large jobs wait over 8 h than under W2 (27–57 against 18–41).
- **By the rule, 16 h.** 12 h has the lowest score; 16 h is within the band of it (8 h is
  just outside). Both have 3 guard failures, so the tie goes to the longer threshold.
- **What the rule hides:** 12 h is the only candidate whose large tail is not longer than W2's,
  and it has the best medium ratio. 16 h's large ratio rests mostly on seed 2, where account021's
  500 GB jobs swing the large tail between runs (§11.8).
- **Decided: 12 h, by the user's override (2026-12-06).** SR-4 promotes medium jobs at 4 h
  and large jobs at 12 h, and never promotes small jobs (`config/triggers_SR.yaml`). The
  initial test's and `R-0405`'s configs pin the SR-4 those runs used (every class at 4 h).

**Policy SR-M4 (requested 2026-12-06): selective reservations for medium jobs only**
(`config/triggers_SR_M4.yaml`). It is SR-4 with `promote_classes: [medium]` and one threshold,
4 h.
- **Promotion:** the controller promotes waiting medium jobs at 4 h. Small and large jobs are
  never promoted, so they keep B1's order.
- **Reservations:** they go only to promoted medium jobs. Small and large jobs get none, because
  `bf_min_prio_reserve` applies to every job. A large job then starts only when it happens to
  fit. Under B1 and W2 any job may hold a reservation, and under SR-4 large jobs get one at
  12 h.
- **Status:** run on `R-0405` (§11.9).

**Reservations limited by class (requested 2026-12-06): policies W2-NS and SR-4L12-NS.** Under
SR, no job reserves until it is promoted, so large jobs lose their reservations for their first
12 h, or for good under SR-M4 (§11.9). These two variants take reservations away from small
jobs only:
- **Small jobs never reserve.** Their QOS gets `MinPrioThreshold=1000000` (sacctmgr's
  spelling: `MinPrioThresh`), Slurm's per-QOS form
  of `bf_min_prio_reserve`. Like SR's unpromoted jobs, they start whenever they fit, never hold
  a reservation, and do not stop the main scheduler (`backfill.c`, `job_scheduler.c`; the runs
  enforce limits, so the threshold applies).
- **Medium and large jobs reserve from submission,** as under W2 and B1.
- **W2-NS:** W2's weights otherwise; static.
- **SR-4L12-NS:** SR-4L12's promotion (medium at 4 h, large at 12 h, small never) on B1's
  weights, without `bf_min_prio_reserve`. Promotion then only raises a starving job's priority
  to the front of the queue.
- **SR-4L8-NS** (requested 2026-12-06, after SR-4L12-NS's seed-3 large tail sat at the 12 h
  threshold, §11.9): SR-4L12-NS with large jobs promoted at 8 h; medium still at 4 h.
- **Setting:** `no_reserve: [small]` and, for SR, `reserve_promoted_only: false` on the policy
  in the run config (`sim/prepare_run.py`, `sim/batch.py`); SR-4L8-NS also overrides
  `promote_after_s`.

What this does to scheduling:
- Only a promoted job holds a reservation.
- When a promoted job cannot start, the main scheduler stops at it. Other jobs start only by
  backfill, which keeps the promoted job's reservation clear.
- Jobs that are not promoted keep B1's order. They start whenever they fit, and none of them
  holds nodes for later.

**The threshold: 4 h for every class, not tuned (R-E); since 2026-12-06, 4 h for medium, 12 h
for large (tuned) and none for small, on request (below).** At first one setting was tested, to see whether
selective reservation improves on wait-time weights at all (requested 2026-12-05). The first
pick, 12 h, came from the earlier cluster's multi-day waits. On `htc32` it would reach almost
only the large class: under B1, 42 of `R-0303-s1`'s 23,606 jobs wait past 12 h. 4 h was picked
because:
- it is below every class's tail wait under B1 (small 5.6 h, medium 6.6 h, large 20.2 h), so a
  job is promoted before it joins its class's tail;
- it is selective. Under B1, 0.7% of `R-0303-s1`'s jobs wait past 4 h (165 of 23,606). Among the
  measured jobs, that is 1.8% of the small and 3.2% of the medium ones, but 52% of the large
  ones: in the large class, most jobs would be promoted;
- it is the same for every promoted class, so the threshold itself favors neither medium nor
  large.

**Why SR might beat wait-time weights:**
- Age weights move every old job up, so fair share counts for less across the whole queue. SR
  changes the order only for starving jobs.
- Under age weights, every tested job still holds a reservation, and those plans keep nodes
  fragmented. Under SR, only starving jobs reserve and the rest backfill freely.
- The starving jobs here are long-limit jobs of a few heavy accounts (§11.3). A reservation is
  what lets a long job start in a busy period; a higher age priority alone may still leave it
  waiting for a gap that never opens.

**Why it might not:**
- A promoted job keeps nodes draining until it starts.
- Many promotions at once bring back the fragmentation of reserving for everyone.
- A job whose earliest start is beyond the backfill window gets no reservation, even when
  promoted. With Slurm's one-day default this left promoted jobs that need a 112-core node
  unreserved, so every policy runs with a 7-day window, the longest time limit (R-F).
- No job reserves for its first 4 h, so typical waits may rise, large jobs' above all (watched
  by the class mean-wait guard).
- 4 h is not tuned, so a poor result may come from the threshold rather than the idea.

### 11.7 Mechanism changes

| Part | Change |
|---|---|
| Snapshot (§7.2) | Adds each waiting job's priority and planned start (`start_time`, which backfill sets for a reserved job) |
| Decision | `decision.json` gains `priorities: {job_id: priority}`. Policies that do not promote leave it empty |
| Apply | The hook sets each listed job's priority, marks it as set directly, and logs it. A job that has started or is unknown is skipped and logged |
| Policy | `signal: starvation` in `controller/policy.py`, with the threshold (4 h). Its memory keeps the promoted set; a job that has left the queue leaves the set |
| Static configuration | `sim/prepare_run.py` writes one `SchedulerParameters` line: `bf_window=10080` for every policy (R-F), and for SR-4 also `bf_min_prio_reserve`. W1–W3 are ordinary `.conf` and `.static` files |
| On a real cluster (not built) | The queue from `squeue --json`; promotion by `scontrol update JobId=<id> Priority=<p>`; `bf_min_prio_reserve` in `slurm.conf` |

**Checks (task 6.3):**
- Policy unit tests, and replay.
- An apply test: a scheduled promotion sets the priority within the tick. The promoted job
  then holds a planned start, and no other job does.
- A run with the hook off on `htc32` that matches the current image (as in task 2.4), so the
  patch does not change the W runs, which run with the hook off.
- `R-0303-s1` under SR-4, whole workload (`sim/replay_check.py`):
  - every tick logged on both sides;
  - every promotion applied;
  - replay exact;
  - run check clean;
  - the share of promoted jobs that get a planned start, reported.

### 11.8 Initial test

`R-0303`, seeds 1–3: three workloads. The bar is chosen here, and SR-4 is first compared with
it.

| Step | Runs |
|---|---|
| Pilot (task 6.4) | W2 and SR-4 on `R-0303-s1`: 2 runs. They measure run time, memory and disk, and set the batch size |
| The bar | W1, W2 and W3 on the three workloads: 9 runs, including the pilot's W2 run |
| SR-4 | On the three workloads: 3 runs, including the pilot's |
| Repeats | W2 and SR-4 twice more on `R-0303-s1`: 4 runs |

That makes 16 runs.
- **Pilot (task 6.4, 2026-12-06):** both runs passed at the first attempt. Each took 38–39
  minutes of real time, 1.17 GB of peak memory, 155 MB of disk and a fifth of a core. SR-4
  promoted 100 jobs (79 large, 21 medium), and every promoted job still waiting at a later tick
  held a reservation.
- **Parallel runs:** the other 14 go at once, about 17 GB of memory and 3 cores in all.
- **Rerun with a 7-day window (task 6.5):** the first 16 runs used Slurm's one-day backfill
  window; after R-F was answered, all 16 are run again with 7 days, at once. The first runs are
  kept in `results/phase6/runs-1day/`.

**Choosing `W*`.**
- **Score:** the geometric mean, over the judged pairs of workload and class, of `S_c`
  divided by W2's `S_c`. A class on a workload is judged when W2's tail wait there is at
  least 2 h (§11.4).
- **Pick:** `W*` is the W setting with the lowest score.
- **Noise band:** per class, the larger relative range of `S_c` over the three runs of W2 and of
  SR-4 on `R-0303-s1`.
- **Ties:** settings within the mean band of each other are tied. A tie goes to the setting
  with fewer guard failures against W2 (§11.9's guards), then to the milder one (the lower age
  rate).
- **Override:** the user can override the pick.

**SR-4 against `W*`.**
- On each workload, by §11.9's workload rule with the noise bands above, SR-4 is one of:
  - better;
  - worse: a judged class's `S_c` is above `W*`'s by more than the band, or a guard fails;
  - neither.
- Also reported: each class's geometric-mean ratio to `W*` over the three workloads, every
  class by account, and the promotions.
- `W*` is picked on the same workloads, which can only flatter the bar.
- This result is reported and stops nothing. The tests (§11.9) start only on the user's
  go-ahead after it.

**Result (task 6.6, 2026-12-06).** Here SR-4 still promoted every class, small jobs included; it
was changed afterwards to promote only medium and large jobs (§11.6). 16 runs with the 7-day window; `results/phase6/initial.json`,
`accounts_initial.json`, `promotions.json` and the figures `fig_tails_initial.png`,
`fig_accounts_initial.png`, `fig_promotions_initial.png`.
- **Noise bands** (seed 1, three runs each): small 66% (W2's runs: 7.4–14.1 h), medium 19%,
  large 7%; mean band 31%. The small class's tail is the least steady.
- **`W*` = W2, accepted by the user 2026-12-06.** All 9 workload–class pairs are judged (W2's
  tail is at least 2 h on each). W2 is the bar for the tests (§11.9).

  | Setting | Score (vs W2) | Guard failures vs W2 |
  |---|---|---|
  | W1 | 0.93 | 1 (small mean wait, seed 3) |
  | W2 | 1.00 | 0 |
  | W3 | 0.92 | 3 (large mean wait and Jain on seed 2; small mean wait on seed 3) |

  The scores are within the 31% band of each other, so all three are tied; W2 has the fewest
  guard failures. W1 and W3 trade one class for another: W3 cuts seed 2's small tail by 70%
  but raises its large tail 3.4×; W1 cuts seed 3's large tail by 78% but doubles its small tail.
- **SR-4 against W2** (tail wait `S_c`, hours):

  | Workload | small | medium | large | Guards failed | Verdict |
  |---|---|---|---|---|---|
  | `R-0303-s1` | 6.7 vs 8.8 (−24%, in band) | 8.0 vs 6.8 (+18%, in band) | 12.7 vs 20.2 (−37%) | none | **better** |
  | `R-0303-s2` | 1.6 vs 8.1 (−81%) | 4.4 vs 4.3 (+3%) | 51.0 vs 11.1 (+361%) | large mean wait, Jain | **worse** |
  | `R-0303-s3` | 1.0 vs 3.1 (−68%) | 5.6 vs 5.4 (+3%) | 24.4 vs 36.4 (−33%) | Jain | **worse** |

  - Geometric-mean ratio to W2 over the three seeds: small 0.36, medium 1.08, large 1.25.
  - Mean wait over all measured jobs is lower under SR-4 on every seed: 20.0 / 14.6 / 13.7 min
    against W2's 26.5 / 26.4 / 21.1. Utilization holds on every seed.
  - **The large tail is account021's 500 GB jobs** (12 cores and 500 GB each, so only the two
    112-core nodes fit them). On seed 2 its five wait 2.5 h each under W2 and 51 h each under
    SR-4; on seed 3 its three wait 53 h under W2 and 33 h under SR-4. The large-class verdicts
    on seeds 2 and 3 rest on these few jobs from one account. The rest of the large class
    (`lg-long`, 97–113 jobs) waits a little longer under SR-4: mean 4.4 h against 3.2 h on
    seed 2, 4.1 h against 3.8 h on seed 3.
  - **Seed 2 has a second run of each setting.** The R-F trial (task 6.5,
    `window_check.json`) ran W2 and SR-4 on `R-0303-s2` with the same inputs (events, configs,
    image, start offset). There account021's five jobs waited 34 h under W2 and 35 h under SR-4,
    so the large tails were 34.1 and 35.1 h (+3%, inside the band), against 11.1 and 51.0 h in
    the matrix runs. Small: W2 2.6 / 8.1 h, SR-4 0.7 / 1.6 h; medium: W2 2.1 / 4.3 h, SR-4
    4.4 / 4.4 h. The bands come from seed 1, where the large tail is steady (7%); on seed 2 it
    moves by a factor of 3 between runs of one setting. The verdicts follow the rule as fixed,
    but seed 2's large-class result is within that run-to-run swing.
  - **The Jain failures are one account:** account098, the main large-job account. Its mean
    bounded slowdown rises from 8.3 to 15.1 (seed 2) and from 12.7 to 19.1 (seed 3), while the
    median account stays at 1.0. Its large jobs over 4 h: 99 under W2, 130 under SR-4 (three
    seeds).
- **By account** (jobs over 4 h, three seeds, W2 → SR-4):
  - Small: account026 99 → 25, account085 95 → 51, account001 43 → 0; the heavy small-job
    accounts lose most of their long waits. One account gains them: account097 0 → 11
    (seed 1).
  - Medium: account067 18 → 0, account079 20 → 22, account065 0 → 4.
  - Large: account098 99 → 130, account017 40 → 37, account021 3 → 8.
- **Promotions** (measured jobs per measured day): 84 on seed 1 (92 small, 11 medium, 65 large
  in two days), 30.5 on seed 2 (57 large), 32.5 on seed 3 (54 large, 11 medium). Wait at
  promotion: median 4.07 h. Promotion to start: median 2.0 / 7.1 / 0.5 h, longest 11 / 47 /
  29 h. Every promoted job that held a planned start started by it (320, 109 and 195 jobs).
- **Reading.** SR-4 cuts the small class's tail and the overall mean wait on every seed, and
  the heavy small-job accounts gain most. Its losses are in the large class and fall on two
  accounts: account021's 500 GB jobs on seed 2, and account098's large jobs on seeds 2 and 3,
  which cause both Jain failures. The large-class tail here is a handful of 500 GB jobs from one
  account, which can swing either way (seed 2 against seed 3). The threshold is not tuned (R-E),
  so this is the result for SR-4 as specified.

### 11.9 Tests

Run only on the user's go-ahead after the initial test (§11.8).

**Workload.** One week-long window: seven measured days, with the same 12 h lead-in and 24 h
lead-out, built like `R-0303` (1 in 28, seeds 1–3). It is chosen after the SR feature is built
(task 6.3), on request (2026-12-05). The scan that picked `R-0303` is the starting point:
enough medium and large jobs doing real work, several accounts per class, and load at 1 in 28.
By default the window comes from months the initial test has not seen (R-G).

**The window: `R-0123`, Tue 23 – Mon 29 January 2024** (task 6.7; lead-in from Jan 22 12:00
UTC, lead-out to Jan 31 00:00). It replaced a first pick, `R-0405`, on request (below).
- **Scan** (`workloads/scan_weeks.py` → `results/workloads/R_week_scan.csv`). The candidates are
  114 week-long windows, one starting at each UTC midnight, whose whole span is clear of the
  holiday week, of March (the initial test's month, which also holds the maintenance week) and
  of the weeks from Jun 17. Every job's keep draw depends only on its own id and the seed, so
  the scan counts what each seed actually keeps.
- **Tests, every seed:**
  - at least 100 measured large jobs;
  - neither medium nor large over 70% one account (as for `R-0303`);
  - small at most 35% one account (added on request after `R-0405`; `R-0303`'s top small
    account had a third);
  - large jobs that do real work: a median run of at least 0.5 h;
  - at least 3 accounts with 5 or more large jobs;
  - a measured-week load of at least 0.8.
- **Only Jan 23 passes.** Without the small-class cap, Jan 23 and Apr 5–7 pass (Jan 22 misses
  only on load, 0.77 on seed 3). account035 is the top small account in all of them: 47–52%
  of the small jobs in the April weeks, 27% here. Any cap from 28% to 46% leaves only Jan 23.
- **Its classes:**
  - **Small:** account035 has 27% of the jobs but only about 9% of the measured
    core-hours.
  - **Medium:** account100 has 50–53% of the jobs.
  - **Large:** account065 has 38–41% of the jobs; 6 accounts have 5 or more.
  - **Large runs:** a median of 0.7–1.6 h, though a quarter to a third run under 5 minutes.
  - **No 112-core-node jobs.**
- **Its risk:** the load is memory-bound, 0.90–0.91 on seeds 1 and 2, and the lead-in runs at
  1.65–1.85. `R-0405` saturated at 0.89 and not at 0.86.

| `R-0123` | Jobs (measured) | Measured small / medium / large | Load (cores or memory, the higher): warm start / lead-in / days 1–7 / week / lead-out |
|---|---|---|---|
| seed 1 | 31,098 (24,786) | 23,633 / 990 / 163 | 0.86 / 1.85 / 1.21 1.48 0.87 0.73 0.94 0.63 1.82 / 0.91 / 0.83 |
| seed 2 | 31,332 (25,061) | 23,909 / 1,006 / 146 | 0.76 / 1.71 / 1.20 1.35 0.90 0.65 0.84 0.83 1.65 / 0.90 / 0.86 |
| seed 3 | 31,210 (24,930) | 23,835 / 952 / 143 | 0.77 / 1.65 / 1.21 0.97 0.87 0.63 0.94 0.57 1.33 / 0.81 / 0.91 |

- **Large accounts** (seed 1): account065 62 jobs (8 cores, 125 GB, about a minute);
  account017 46 (40 cores, 256 GB, about 1.2 h); account069 21 (4 cores, 200 GB, about 12 h);
  account092 12 (8 cores, 115 GB, about 68 h); account058 8; account029 6 (32 cores, 62 GB,
  about 115 h; 11–19% of the week's core-hours).
- **Runs:** `config/evaluation_sr_test.yaml`, all 13 at once.

**The first pick, `R-0405` (Fri 5 – Thu 11 April 2024), set aside.** It was picked by the
tests above without the small-class cap: it had the most accounts per medium and large class.
- **The runs:** all 13 ran and passed their checks (`config/evaluation_sr_test_R0405.yaml` →
  `results/phase6/metrics_R0405.csv`, `accounts_R0405.csv`).
- **The cause:** account035 sends 47% of its small jobs, about 14.5k a week: 1 core, 3 GB and
  about 80 minutes each, 30–32% of the measured core-hours. On seeds 1 and 3 (utilization
  0.89–0.91) fair-share holds them back, and the queue saturates.
- **Small mean waits:**
  - seeds 1 and 3: B1 4.2–6.0 h, W2 4.4–5.1 h, SR-4 2.0–2.6 h;
  - seed 2 (utilization 0.85): 23–40 minutes.
- **The account's share of the long waits:** under W2, 10–11.5k small jobs wait over 4 h on
  seeds 1 and 3, and 9.4k and 10.7k of them are account035's.
- **SR-4's response:**
  - it promotes 13–19k jobs on seed 1 and 9.3k on seed 3, against about 1,000 on seed 2;
  - it cuts the small tail from 28–31 h to 9–11 h;
  - it raises medium and large mean waits 2–6 times (on seed 1, medium from 55 to 315
    minutes).

  The small class's tail mostly measures one account held back by fair-share, so the window
  was set aside (requested 2026-12-06).

**Tests on `R-0405` after all (requested 2026-12-06).** Once SR-4 stopped promoting small jobs,
the tests were run on `R-0405` (`config/evaluation_sr_test_R0405.yaml`).
- **Reused:** W2's runs (three seeds, and its two seed-1 repeats) and B1's (three seeds).
- **New, 10 runs:** each of the two policies below on the three seeds, and twice more on
  seed 1 for its noise band:
  - `SR-4L12`, today's SR-4: medium at 4 h, large at 12 h, small never;
  - `SR-M4`: medium at 4 h only.
- **Kept as a record:** the earlier SR-4 runs (every class at 4 h).
- **Not run:** `R-0123` stays built but has no runs.

**Results on `R-0405` (task 6.7's runs; the answer, task 6.8, is at the end of this section).** All 10
new runs passed their checks, and none promoted a job outside its classes. Per run, SR-4L12
promoted 151–555 jobs (medium 144–355, large 7–225) and SR-M4 122–358. The earlier SR-4
promoted 992–15,031. Seeds 1 / 2 / 3, small / medium / large:

| Policy | Tail `S_c` (h) | Mean wait (min) | Utilization | Jain (bsld) |
|---|---|---|---|---|
| B1 | 29.8/19.5/7.5 · 9.9/11.3/5.0 · 26.8/18.0/6.4 | 358/64/94 · 37/53/50 · 250/92/70 | 0.904 · 0.847 · 0.892 | 0.39 · 0.44 · 0.32 |
| W2 | 28.5/14.7/7.4 · 10.0/10.9/5.2 · 30.5/16.9/7.0 | 304/55/76 · 40/46/58 · 265/92/77 | 0.908 · 0.847 · 0.892 | 0.44 · 0.43 · 0.34 |
| SR-4L12 | 16.4/6.7/16.0 · 8.6/5.4/13.8 · 20.2/6.6/18.9 | 154/133/361 · 16/69/144 · 94/115/349 | 0.912 · 0.849 · 0.896 | 0.56 · 0.21 · 0.29 |
| SR-M4 | 11.6/7.5/37.9 · 7.5/5.6/13.4 · 9.0/6.6/33.6 | 93/135/384 · 14/63/119 · 32/90/370 | 0.918 · 0.849 · 0.900 | 0.51 · 0.28 · 0.30 |

- **Noise bands** (seed 1, the larger relative range of W2 and the policy): SR-4L12 small 0.12,
  medium 0.20, large 0.28; SR-M4 0.10, 0.20, 0.28.
- **Against W2 by the workload rule:** both are worse on all three seeds.
  - Small and medium tails are lower by more than the band. The geometric-mean tail ratios are
    SR-4L12 0.69 and 0.44, and SR-M4 0.45 and 0.47.
  - The large tail is higher by more than the band, 2.49 and 3.98 times W2's.
  - Guards failed: large mean wait on every seed; medium mean wait on seeds 1 and 2; Jain on
    seed 2.
  - Against B1 the verdicts are the same.
- **All-class score against W2** (as `W*` was chosen): SR-4L12 0.91, SR-M4 0.94 and B1 1.02,
  with 6, 6 and 0 guard failures. The earlier SR-4 scores 0.74 with 7.
- **Likely reading (not checked job by job):** under SR, only promoted jobs reserve. So medium
  jobs before 4 h, large jobs before 12 h (under SR-M4, always) and small jobs start only by
  backfill. Under W2 and B1, every job can reserve.
  - This would explain why medium mean waits rise while their tails fall.
  - It would explain large tails near 12 h plus the time to find room (SR-4L12), or 34–38 h
    with no reservation at all (SR-M4).
  - Large jobs waiting over 8 h: W2 has 0–1 a seed, SR-4L12 22–54, SR-M4 11–43.

**Runs.** `W*` and SR-4 on the three seeds, and twice more each on seed 1: 10 runs. B1 on the
three seeds, with no repeats: 3 runs (requested 2026-12-06). 13 runs in all. On `R-0405` the
tested SR policies are SR-4L12 (today's SR-4) and SR-M4, five runs each, against W2's five and
B1's three runs there (above). The rules below apply to each, with "SR-4" read as the policy
tested.

**Pass rules (fixed before the runs):**
- **Noise band** `b_c`: per class, the larger relative range of `S_c` over the three seed-1
  runs of `W*` and of SR-4.
- **Judged class:** a class is judged on a workload when `W*`'s tail wait there is at least
  2 h.
- **Better on a workload:** SR-4 is better when all three of these hold:
  1. no judged class's `S_c` is above `W*`'s by more than `b_c`;
  2. at least one judged class's `S_c` is below `W*`'s by more than `b_c`;
  3. the guards hold:
     - no class's mean wait is more than 25% above `W*`'s, unless the rise is 10 minutes or
       less (small jobs' mean waits are minutes);
     - utilization is at most 1 point lower;
     - Jain is at most 0.05 lower.
- **Answer:** yes if better on all three seeds; partly if on one or two; no if on none.

**Baseline B1 (requested 2026-12-06).** B1 is SR-4's own weights without promotion, and the
base that `W*` changes, so it shows what each one adds. `W*` and SR-4 are each compared with B1
on every seed by the workload rule above, with B1 in `W*`'s place:
- the same noise bands `b_c` (B1 has no repeats);
- a class is judged where B1's tail wait is at least 2 h;
- the guards are taken against B1.

Each gets better, worse or neither on each seed, and each class's geometric-mean ratio to B1
over the three seeds. This is reported beside the answer and does not change it, since the
question (§11.1) is SR-4 against the best wait-time weights.

**Also reported, not judged:**
- each class's 99th percentile, longest wait, and jobs over 4 h and 8 h;
- each class's geometric mean of the `S_c` ratios over the three seeds;
- promotions: count per day, class shares, wait at promotion, time from promotion to start,
  and the share that start by their planned start;
- the week day by day;
- every class by account (§11.4), B1's, the bar's and SR-4's side by side.

**The answer (task 6.8, 2026-12-06): no, for SR-4 and for SR-M4.**
- **Source:** `evaluation/sr_tests.py` writes `results/phase6/comparison.json`, `days_test.csv`,
  `accounts_test.json` and `promotions_test.json`.
- **Figures:** `evaluation/figures_tests.py` draws `fig_tails_test.png`, `fig_days_test.png`,
  `fig_accounts_test.png` and `fig_promotions_test.png`.
- **The numbers:** the table and noise bands under "Results on `R-0405`" above.

| Against | SR-4 (SR-4L12) | SR-M4 | W2 |
|---|---|---|---|
| W2 (the answer) | worse on seeds 1, 2, 3: **no** | worse on seeds 1, 2, 3: **no** | — |
| B1 (the baseline) | worse on seeds 1, 2, 3 | worse on seeds 1, 2, 3 | better, neither, worse |
| Tail ratio to W2, small / medium / large | 0.69 / 0.44 / 2.49 | 0.45 / 0.47 / 3.98 | — |
| Tail ratio to B1, small / medium / large | 0.71 / 0.39 / 2.60 | 0.46 / 0.41 / 4.15 | 1.03 / 0.88 / 1.04 |

- **Why "worse":** on every seed, each SR policy cuts the small and medium tails by more than
  the band, but the large tail rises by more than the band. Guards also fail:
  - large mean wait, on every seed;
  - medium mean wait, on seeds 1 and 2;
  - Jain, on seed 2.
- **W2 against B1:**
  - better on seed 1 (medium tail 24% shorter);
  - neither on seed 2;
  - worse on seed 3 (small tail 14% longer, band 12%).

  On this window the age weights add little to B1.
- **The earlier SR-4 (every class at 4 h; a record, not an answer):** also worse on all three
  seeds (large tail 52–76% longer; the medium and large mean-wait guards, and Jain on seed 2).
  Its all-class score against W2 is still the lowest: 0.74, against SR-4L12 0.91, SR-M4 0.94
  and B1 1.02.
- **Jobs over 4 h** per seed, small / medium / large (of about 31k, 840–880 and 118–146
  measured jobs):

  | Policy | Seed 1 | Seed 2 | Seed 3 |
  |---|---|---|---|
  | W2 | 10,061 / 28 / 9 | 1,308 / 28 / 13 | 11,546 / 86 / 4 |
  | SR-4L12 | 6,212 / 279 / 65 | 319 / 119 / 28 | 3,681 / 260 / 67 |
  | SR-M4 | 4,930 / 288 / 46 | 288 / 102 / 28 | 728 / 159 / 46 |

  Under SR, more medium jobs wait past 4 h, until their promotion. Fewer wait past 8 h:
  W2 has 12–62 a seed, the SR policies 0–2.
- **Promotions** (`promotions_test.json`):
  - medium jobs are promoted at 4.1 h (median) and start 0.5–0.6 h later (90th percentile
    1.0–1.5 h, longest 6.2 h);
  - SR-4L12's large jobs are promoted at 12.1 h and start 1.1–2.1 h later (longest 9.3 h);
  - 77–88% of promoted jobs held a planned start, and every one of them started by it.

  So the large tail under SR-4L12 is mostly the 12 h spent waiting for promotion.
- **The week day by day** (`fig_days_test.png`): the large class's extra wait falls on the busy
  days.
  - Seed 1, days 5–7: SR-4L12's mean wait is 10–13 h, W2's 1–6 h.
  - Seed 3, days 1–2 and 7: SR-4L12's is 10–14 h, W2's 1–3 h.
- **By account** (`accounts_test.json`), jobs over 4 h summed over the three seeds:
  - the small tail is still mostly account035: 21.2k under W2, 9.8k under SR-4L12 and 5.8k
    under SR-M4;
  - the large class's extra waits are spread over its accounts. Under SR-4L12: account058
    rises from 11 to 38, account013 from 6 to 43, account042 from 5 to 24.

**Reservations limited by class (task 6.8a, requested 2026-12-06).** W2-NS and SR-4L12-NS
(§11.6) on `R-0405`, each on the three seeds and twice more on seed 1: all 10 runs pass. They
are judged by the workload rule against W2 and B1, beside the answer, which they do not change.
- **The reservation check** (SR-4L12-NS's seed-1 logs, jobs past 4 h not yet promoted): 0 of
  9,167 small jobs held a planned start, against 60 of 75 medium and 5 of 5 large.
- **The first launch failed** (every run stopped in 2 minutes): sacctmgr refuses the option
  spelled `MinPrioThreshold` and takes `MinPrioThresh`, so the small QOS was never created.

Seeds 1 / 2 / 3, small / medium / large, with W2 for reference:

| Policy | Tail `S_c` (h) | Mean wait (min) | Utilization | Jain (bsld) |
|---|---|---|---|---|
| W2 | 28.5/14.7/7.4 · 10.0/10.9/5.2 · 30.5/16.9/7.0 | 304/55/76 · 40/46/58 · 265/92/77 | 0.908 · 0.847 · 0.892 | 0.44 · 0.43 · 0.34 |
| W2-NS | 29.0/16.5/9.2 · 9.9/8.7/6.9 · 24.5/14.4/6.6 | 285/64/82 · 37/46/72 · 268/79/75 | 0.906 · 0.847 · 0.887 | 0.45 · 0.35 · 0.36 |
| SR-4L12-NS | 26.6/5.2/6.1 · 9.9/4.9/7.1 · 22.4/6.5/11.8 | 278/53/65 · 32/40/63 · 226/55/83 | 0.908 · 0.847 · 0.891 | 0.49 · 0.37 · 0.45 |

| | W2-NS | SR-4L12-NS |
|---|---|---|
| Against W2, seeds 1 / 2 / 3 | neither, worse, better: **partly** | better, worse, worse: **partly** |
| Against B1, seeds 1 / 2 / 3 | neither, worse, better | better, worse, worse |
| Tail ratio to W2, small / medium / large | 0.93 / 0.91 / 1.15 | 0.88 / 0.39 / 1.24 |
| All-class score against W2 (guard failures) | 0.99 (1) | 0.75 (1) |
| Noise bands, small / medium / large | 0.06 / 0.22 / 0.28 | 0.04 / 0.20 / 0.48 |

- **SR-4L12-NS, seed by seed:**
  - seed 1, better: medium tail 65% shorter, small 6% (band 4%), large 18% shorter; every
    guard holds;
  - seed 2, worse only by the Jain guard: 0.374 against W2's 0.425, a drop of 0.051 (limit
    0.05). The medium tail is 55% shorter, and the large tail 37% longer, inside its band;
  - seed 3, worse: large tail 11.8 h against 7.0 h (69% longer, band 48%). Four account013
    jobs (20 cores, 25 GB) held reservations planned 6–18 h ahead but started only after
    promotion at 12.2 h, then within 0.7 h. Small tail 27% and medium 62% shorter.
- **SR-4L12-NS's mean waits:** no class's mean wait rises past its guard on any seed, unlike
  SR-4L12's. Medium mean waits fall: 53 / 40 / 55 minutes against W2's 55 / 46 / 92.
- **SR-4L12-NS's promotions:** 43–112 a run (medium 43–106, large 0–6), against 151–555
  under SR-4L12. Promoted jobs start soon: median 0.1–0.4 h, longest 2.6 h.
- **W2-NS:** stopping small jobs from reserving changes little on its own; the small tail is
  0.93 of W2's. It is worse on seed 2 by the large tail (32% longer, band 28%) and Jain (0.353).
  So the small class's gain under SR-4L12 and SR-M4 came mostly from medium and large jobs not
  reserving.
- **Reading:** SR-4L12-NS keeps most of SR's gain for medium jobs without its cost to large
  jobs on two seeds of three, but loses most of the small class's gain. Its two failures are a
  Jain drop just past the limit and a seed where the 12 h large threshold sets the large tail.

**Large jobs promoted at 8 h (task 6.8b, requested 2026-12-06).** SR-4L8-NS (§11.6) on
`R-0405`, on the three seeds and twice more on seed 1: all 5 runs pass (102–109 minutes). It
is judged like the other variants.

Seeds 1 / 2 / 3, small / medium / large:

| Policy | Tail `S_c` (h) | Mean wait (min) | Utilization | Jain (bsld) |
|---|---|---|---|---|
| W2 | 28.5/14.7/7.4 · 10.0/10.9/5.2 · 30.5/16.9/7.0 | 304/55/76 · 40/46/58 · 265/92/77 | 0.908 · 0.847 · 0.892 | 0.44 · 0.43 · 0.34 |
| SR-4L12-NS | 26.6/5.2/6.1 · 9.9/4.9/7.1 · 22.4/6.5/11.8 | 278/53/65 · 32/40/63 · 226/55/83 | 0.908 · 0.847 · 0.891 | 0.49 · 0.37 · 0.45 |
| SR-4L8-NS | 26.5/6.0/6.4 · 10.2/4.6/5.1 · 21.9/7.3/10.0 | 264/55/83 · 42/38/58 · 217/55/86 | 0.909 · 0.846 · 0.889 | 0.47 · 0.44 · 0.51 |

| | SR-4L12-NS | SR-4L8-NS |
|---|---|---|
| Against W2, seeds 1 / 2 / 3 | better, worse, worse: **partly** | better, better, worse: **partly** |
| Against B1, seeds 1 / 2 / 3 | better, worse, worse | better, better, worse |
| Tail ratio to W2, small / medium / large | 0.88 / 0.39 / 1.24 | 0.88 / 0.42 / 1.07 |
| All-class score against W2 (guard failures) | 0.75 (1) | **0.73 (0)** |
| All-class score against B1 (guard failures) | 0.74 (1) | 0.72 (0) |
| Noise bands, small / medium / large | 0.04 / 0.20 / 0.48 | 0.04 / 0.20 / 0.29 |

- **SR-4L8-NS, seed by seed:**
  - seed 1, better: medium tail 60% shorter, small 7% (band 4%), large 14% shorter, inside
    its band; every guard holds;
  - seed 2, better: medium tail 58% shorter; small and large within 2% of W2's. Jain is 0.437
    against W2's 0.425, so the guard SR-4L12-NS failed here holds. On seed 1 Jain moves by
    0.02 between runs of one policy;
  - seed 3, worse: large tail 10.0 h against W2's 7.0 h (42% longer, band 29%), down from
    SR-4L12-NS's 11.8 h. The same four account013 jobs (20 cores, 25 GB) are the tail. They
    are promoted at 8.2 h, while 22 promoted medium jobs are also waiting, and start 0.9–3.8 h
    later (waits 9.1–12.0 h, against 12.3–12.9 h under SR-4L12-NS). Small tail 28% and
    medium 57% shorter.
- **No guard fails on any seed** against W2 or B1. Large mean waits are within 12% of W2's
  (83 / 58 / 86 minutes against 76 / 58 / 77); medium mean waits are 55 / 38 / 55 against
  W2's 55 / 46 / 92.
- **Promotions:** 28–114 a run (medium 28–107, large 0–7). Promoted jobs start soon: median
  0.2–0.4 h, longest 3.8 h (seed 3's large jobs).
- **Reading:** promoting large jobs at 8 h instead of 12 h keeps SR-4L12-NS's gains for
  medium jobs, brings the large tail closer to W2's (ratio 1.07 against 1.24) and removes the
  one guard failure. SR-4L8-NS is the best policy on `R-0405` and the only SR policy with no
  guard failure, but it is still better than W2 on two seeds of three, not all three: on seed 3
  four large jobs still wait 9–12 h.

### 11.10 Outputs

- `config/priority/W1`–`W3` (`.conf`, `.static`, `.qos`); `config/triggers_SR.yaml`;
  `config/evaluation_sr_initial.yaml`, `config/evaluation_sr_test.yaml` (`R-0123`, not run),
  `config/evaluation_sr_test_R0405.yaml` (the tests), `config/evaluation_sr_tune.yaml` and
  `config/triggers_SR_M4.yaml`.
- `sim/patches/policy_hook.patch` (the snapshot, decision and apply changes of §11.7);
  `controller/policy.py` (`signal: starvation`); `sim/phase6_checks.py` → the checks in
  `results/phase6/`.
- `evaluation/metrics.py`: the starvation measures. `evaluation/starvation.py` → for the
  initial test `results/phase6/initial.json` (the choice of `W*`, and SR-4 against it), for the
  tests `evaluation/sr_tests.py` → `comparison.json` (the answer for SR-4 and SR-M4, the
  variants W2-NS, SR-4L12-NS and SR-4L8-NS, each and `W*` against B1, and the extras), `days_test.csv`, `accounts_test.json` and
  `promotions_test.json`. Every class by account for the initial test is in
  `accounts_initial.json`, with its promotions in `promotions.json`. Figures:
  `evaluation/figures_initial.py` and `evaluation/figures_tests.py`.
- The week-long test window in `config/replay.yaml`.
- `REPORT.md`: Phase 6. `REPORT_R0405.md` (requested 2026-12-07): every policy run on `R-0405`
  against B1, with `evaluation/figures_b1.py` → `results/phase6/fig_vs_b1.png`; the record SR-4
  is judged against B1 too.

### 11.11 Open questions

Approved 2026-12-05: R-C, R-E and R-G answered, R-A in part (no comparison with earlier
methods); the defaults kept for R-A's bar, R-B, R-D, R-F, R-H and R-I.

| # | Question | Default |
|---|---|---|
| R-A | The bar ("wait-time weights") | **Answered:** no comparison with earlier methods (2026-12-05), so earlier strategies are not compared. The bar is the best of the static age-weight settings W1–W3 in the initial test: W2, accepted 2026-12-06 (§11.8). B1, the base weights, is run on the three test seeds and compared as a baseline (requested 2026-12-06, §11.9); it is not run in the initial test |
| R-B | Starvation measure | Tail wait: the mean of the class's longest-waiting 1%, at least 5 jobs. Alternatives: the 99th percentile; the longest wait; jobs over 4 h; job-hours waited past 4 h |
| R-C | Job classes | **Answered 2026-12-05:** the three size classes, scaled to `htc32`'s 64-core node (§11.2). Alternative: the nine size × time classes, though some have too few jobs for a tail |
| R-D | What a promotion gives | Both a reservation and the front of the queue. Not tried: reservations by time waited without moving jobs (Slurm's `bf_min_age_reserve`) |
| R-E | Threshold | **Answered 2026-12-05:** not tuned; one setting for every class. Picked for `htc32`: 4 h (SR-4, §11.6). The first pick, 12 h, would reach almost only the large class here. **Changed 2026-12-06 (requested):** small jobs are never promoted; medium stays at 4 h; large was tuned on `R-0303` (8, 12 or 16 h; §11.6) and set to 12 h (the rule picked 16 h; overridden) |
| R-F | Backfill window | **Answered 2026-12-06:** 7 days (`bf_window=10080`) for every policy, the bar included. Task 6.3 kept Slurm's one-day default because promoted jobs had a planned start, but backfill also keeps an estimated start for jobs it cannot reserve for. In task 6.5, on `R-0303-s2` under SR-4, five promoted jobs that need a 112-core node (500 GB each) had their earliest start 3–6 days ahead, beyond one day, so they got no reservation; they waited 39 h after promotion, and in one run never started. With 7 days they get staggered reservations (112 of 114 promoted jobs held one) and the run ends cleanly. Seven days is the longest time limit, which Slurm's documentation advises as a minimum against starvation. It also changes the bar: W2's same five jobs wait 34 h instead of minutes, while its small and medium tails shorten (trial, `results/phase6/window_check.json`) |
| R-G | Workloads | **Answered 2026-12-05:** `htc32` replay windows at 1 in 28, picked for the scaled classes (§11.2). Initial test: `R-0303`, seeds 1–3 (the other windows removed on request). Tests: one week-long window, chosen after the SR feature is built (task 6.3): `R-0123` (Tue 23 – Mon 29 January 2024, task 6.7), from a month the initial test has not seen, as by default; with a cap on the small class's top account (at most 35%, requested 2026-12-06) after the first pick, `R-0405`, saturated on one account's small jobs. The tests then ran on `R-0405` after all (requested 2026-12-06), once SR-4 stopped promoting small jobs; `R-0123` has no runs. Default kept: seeds 1–3 (five or six seeds of `R-0303` would steady the large-class tail, but they share the window's jobs) |
| R-H | Pass rule, calm classes and guards | §11.9: on every seed, better beyond noise in at least one judged class, no judged class worse beyond noise, and the guards holding. A class is judged where the bar's tail is at least 2 h. The mean-wait guard ignores rises of 10 minutes or less |
| R-I | Hook on in SR runs only | No hook-on control, reported as a limitation. Alternative: `W*` with the hook on and never promoting, on the seed-1 workloads (2 initial-test runs and 3 test runs) |
