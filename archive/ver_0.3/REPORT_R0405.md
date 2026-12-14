# REPORT — Starvation on `R-0405`: W2 and the SR policies against B1 (ver_0.3)

> **Do any of these policies improve job starvation on the cluster?**

Seven policies are compared with B1, the cluster's base priority setting, on one replayed week
(`R-0405`, three seeds). B1 is the baseline throughout; the policies are not ranked against
each other. All paths are relative to `ver_0.3/`. The full design is in SPEC §11, and the wider
Phase 6 report is in [REPORT.md](REPORT.md) §5.

The workloads are adapted from the CC-IN2P3 2024 Workload Dataset (Cochard & Simon,
[doi:10.5281/zenodo.18668107](https://doi.org/10.5281/zenodo.18668107)), licensed under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); [NOTICE.md](NOTICE.md) lists the changes.

## Answer

**No policy improves starvation on every seed.** By the rule below, a policy improves
starvation on a seed when some class's longest waits are shorter than B1's beyond noise, no
class's are longer beyond noise, and the guards hold.

| Policy | Seed 1 | Seed 2 | Seed 3 | Answer |
|---|---|---|---|---|
| W2 | better | neither | worse | partly |
| W2-NS | neither | worse | better | partly |
| SR-4 | worse | worse | worse | **no** |
| SR-4L12 | worse | worse | worse | **no** |
| SR-M4 | worse | worse | worse | **no** |
| SR-4L12-NS | better | worse | worse | partly |
| SR-4L8-NS | **better** | **better** | worse | partly |

- **SR-4L8-NS comes closest.** It is better on seeds 1 and 2 with no guard failure on any seed.
  On seed 3 its large tail is 10.0 h against B1's 6.4 h.
- **SR-4, SR-4L12 and SR-M4 make starvation worse on every seed.** They shorten the small and
  medium tails by a lot, but the large tail grows 1.5–5 times and the medium and large mean
  waits rise past the guard.
- **W2, W2-NS and SR-4L12-NS each improve on one seed.** W2 is worse on seed 3 by the small
  tail. W2-NS is worse on seed 2 by the large tail and two guards. SR-4L12-NS is worse on seed 2
  by Jain and on seed 3 by the large tail.
- **Class by class:** every SR policy shortens the medium tail beyond noise on every seed. No
  policy shortens the large tail beyond noise on any seed.

## 1. Setting

| Item | What |
|---|---|
| Cluster `htc32` | A 1/32 copy of the trace's htc nodes: 6 nodes of 64 cores and 284 GB, 2 nodes of 112 cores and 574 GB; 608 cores in one partition. Slurm's backfill scheduler with a 7-day window (SPEC §11.2) |
| Size classes | The three QOS: **small** up to 4 cores and 17.75 GB, **medium** up to 16 cores and 71 GB, **large** above |
| Workload `R-0405` | The trace replayed in its own order, 1 job in 28: the jobs running and waiting at the start, a 12 h lead-in, seven measured days (Fri 5 – Thu 11 April 2024) and a 24 h lead-out. Seeds 1–3 draw different jobs; about 43k jobs per seed, of which about 31k small, 840–880 medium and 118–146 large are measured |
| Load | Utilization 0.89–0.91 on seeds 1 and 3, 0.85 on seed 2. One account, account035, sends 47% of the small jobs; on seeds 1 and 3 fair share holds them back and the small queue saturates |
| Runs | One per policy and seed, and for every policy but B1 two more on seed 1 for the noise band: 38 runs, all passing their checks (SPEC §11.9) |

**Policies.** B1 is the example on Slurm's multifactor priority page: fair share 10,000, age
1,000, job size 1,000. Every other policy starts from it.

| Policy | What it changes from B1 |
|---|---|
| **B1** | Nothing: the baseline |
| W2 | Age weight 10,000 over 8 h, so a job that has waited 8 h has gained the whole fair-share range |
| W2-NS | W2, and small jobs may never hold a backfill reservation |
| SR-4 | Selective reservations: no job may hold a backfill reservation until the controller promotes it. A promoted job also goes to the front of the queue. Every class is promoted at 4 h |
| SR-4L12 | SR-4 with medium jobs promoted at 4 h, large at 12 h, small never |
| SR-M4 | SR-4 with only medium jobs promoted, at 4 h |
| SR-4L12-NS | SR-4L12's promotion, but medium and large jobs may reserve from submission and small jobs never; promotion only moves a job to the front |
| SR-4L8-NS | SR-4L12-NS with large jobs promoted at 8 h |

Promotion sets a waiting job's priority to 1,000,000 plus its minutes waited, every 10 minutes,
so promoted jobs start oldest first. Reservations are held back with Slurm's
`bf_min_prio_reserve` (all jobs) or a QOS's `MinPrioThresh` (the `-NS` policies' small jobs).

## 2. How starvation is judged

- **Measure:** each class's **tail wait** `S_c`, the mean wait of its longest-waiting 1% of
  measured jobs, and at least 5 jobs. It follows the jobs that starve rather than the typical
  job. Also reported: jobs waiting over 4 h and 8 h, and the longest wait.
- **Noise band** `b_c`: per class, the larger relative range of `S_c` over the three seed-1 runs
  of W2 and of the policy (for W2 itself, SR-4L12's). B1 has one run per seed, so W2's spread
  stands in for B1's own.
- **Judged class:** where B1's tail is at least 2 h, which holds for every class on every seed.
- **Better on a seed:** no class's `S_c` above B1's by more than `b_c`; at least one below by
  more than `b_c`; and the guards hold against B1:
  - no class's mean wait more than 25% above B1's, unless the rise is 10 minutes or less;
  - utilization at most 1 point lower;
  - Jain's fairness index over accounts at most 0.05 lower.
- **Worse:** a class above by more than `b_c`, or a guard fails. Otherwise **neither**.
- **Answer per policy:** yes if better on all three seeds, partly on one or two, no on none.

This is SPEC §11.9's rule with B1 in the bar's place. Source: `results/phase6/comparison.json`
(`against_baseline`), by `evaluation/sr_tests.py`.

## 3. Results

### 3.1 Tail wait by class

Tail wait `S_c` in hours, small / medium / large:

| Policy | Seed 1 | Seed 2 | Seed 3 |
|---|---|---|---|
| **B1** | 29.8 / 19.5 / 7.5 | 9.9 / 11.3 / 5.0 | 26.8 / 18.0 / 6.4 |
| W2 | 28.5 / 14.7 / 7.4 | 10.0 / 10.9 / 5.2 | 30.5 / 16.9 / 7.0 |
| W2-NS | 29.0 / 16.5 / 9.2 | 9.9 / 8.7 / 6.9 | 24.5 / 14.4 / 6.6 |
| SR-4 | 9.0 / 10.3 / 11.3 | 5.4 / 6.0 / 9.1 | 10.8 / 10.8 / 11.3 |
| SR-4L12 | 16.4 / 6.7 / 16.0 | 8.6 / 5.4 / 13.8 | 20.2 / 6.6 / 18.9 |
| SR-M4 | 11.6 / 7.5 / 37.9 | 7.5 / 5.6 / 13.4 | 9.0 / 6.6 / 33.6 |
| SR-4L12-NS | 26.6 / 5.2 / 6.1 | 9.9 / 4.9 / 7.1 | 22.4 / 6.5 / 11.8 |
| SR-4L8-NS | 26.5 / 6.0 / 6.4 | 10.2 / 4.6 / 5.1 | 21.9 / 7.3 / 10.0 |

Change from B1's tail, seeds 1 / 2 / 3, and the noise band. **Bold:** beyond the band.

| Policy | Small | Medium | Large |
|---|---|---|---|
| W2 (band 12 / 20 / 28%) | −5 / +1 / **+14%** | **−24** / −3 / −6% | −1 / +4 / +9% |
| W2-NS (6 / 22 / 28%) | −3 / −1 / **−9%** | −15 / **−23** / −20% | +23 / **+37** / +2% |
| SR-4 (6 / 20 / 28%) | **−70 / −45 / −60%** | **−47 / −47 / −40%** | **+51 / +83 / +76%** |
| SR-4L12 (12 / 20 / 28%) | **−45 / −14 / −25%** | **−66 / −52 / −63%** | **+114 / +177 / +195%** |
| SR-M4 (10 / 20 / 28%) | **−61 / −25 / −67%** | **−61 / −50 / −63%** | **+408 / +167 / +425%** |
| SR-4L12-NS (4 / 20 / 48%) | **−11** / 0 / **−16%** | **−73 / −57 / −64%** | −18 / +42 / **+84%** |
| SR-4L8-NS (4 / 20 / 29%) | **−11** / +3 / **−18%** | **−69 / −60 / −60%** | −14 / +2 / **+55%** |

- **Medium:** every SR policy cuts the medium tail by 40–73% on every seed. W2 and W2-NS each
  do so beyond noise on one seed.
- **Small:** SR-4, SR-4L12 and SR-M4 cut it on every seed, by up to 70%. SR-4L12-NS and
  SR-4L8-NS cut it by 11–18% on seeds 1 and 3, and not on seed 2, where the small queue is
  short. W2 lengthens it on seed 3.
- **Large:** no policy cuts it beyond noise on any seed. SR-4, SR-4L12 and SR-M4 lengthen it on
  every seed. Under them a large job cannot reserve until it is promoted, so it waits out the
  threshold (or, under SR-M4, never reserves). The `-NS` policies, where large jobs reserve from
  submission, lengthen it on one seed each.

![Each policy against B1: tail and mean wait by class](results/phase6/fig_vs_b1.png)

### 3.2 Other starvation measures

Jobs waiting over 4 h and over 8 h, summed over the three seeds, small / medium / large; and the
longest wait on any seed:

| Policy | Over 4 h | Over 8 h | Longest wait (h) |
|---|---|---|---|
| **B1** | 22,603 / 157 / 34 | 15,463 / 100 / 3 | 32.7 / 24.1 / 8.4 |
| W2 | 22,915 / 142 / 26 | 15,676 / 86 / 2 | 33.6 / 21.2 / 13.3 |
| W2-NS | 19,717 / 152 / 35 | 14,833 / 67 / 5 | 29.3 / 21.5 / 13.1 |
| SR-4 | 18,166 / 1,059 / 178 | 2,285 / 224 / 47 | 12.5 / 12.2 / 13.0 |
| SR-4L12 | 10,212 / 658 / 160 | 6,615 / 1 / 122 | 29.6 / 8.1 / 21.3 |
| SR-M4 | 5,946 / 549 / 120 | 2,788 / 2 / 77 | 20.0 / 10.3 / 38.4 |
| SR-4L12-NS | 19,220 / 162 / 33 | 14,250 / 0 / 6 | 26.9 / 6.7 / 12.9 |
| SR-4L8-NS | 19,504 / 135 / 34 | 14,029 / 0 / 6 | 34.2 / 7.6 / 12.0 |

- **Medium jobs over 8 h** fall from B1's 100 to 0–2 under every SR policy except SR-4 (224).
  Under the SR policies the longest medium wait falls from 24.1 h to 6.7–12.2 h.
- **Under SR-4, SR-4L12 and SR-M4, more medium and large jobs wait past 4 h** (549–1,059 medium,
  120–178 large, against 157 and 34). Those are the jobs waiting for promotion. Large jobs over
  8 h rise from 3 to 47–122.
- **Under the `-NS` policies, large jobs over 8 h are 6 against B1's 3,** and the longest large
  wait is 12–13 h against 8.4 h.
- **Small jobs over 8 h** are mostly account035's. Only SR-4, SR-4L12 and SR-M4 cut them by much
  (2.3k–6.6k against 15.5k).

### 3.3 What the policies cost

Mean wait over all measured jobs (minutes), utilization and Jain's index over accounts, seeds
1 / 2 / 3:

| Policy | Mean wait | Utilization | Jain | Guard failures against B1 |
|---|---|---|---|---|
| **B1** | 349 / 38 / 245 | 0.904 / 0.847 / 0.892 | 0.39 / 0.44 / 0.32 | — |
| W2 | 297 / 40 / 260 | 0.908 / 0.847 / 0.891 | 0.44 / 0.43 / 0.34 | 0 |
| W2-NS | 279 / 37 / 262 | 0.906 / 0.847 / 0.887 | 0.45 / 0.35 / 0.36 | 2: seed 2, large mean wait and Jain |
| SR-4 | 160 / 25 / 122 | 0.903 / 0.848 / 0.892 | 0.43 / 0.36 / 0.58 | 7: medium and large mean wait on every seed, Jain on seed 2 |
| SR-4L12 | 154 / 18 / 96 | 0.912 / 0.849 / 0.896 | 0.56 / 0.21 / 0.29 | 7: medium and large mean wait on every seed, Jain on seed 2 |
| SR-M4 | 96 / 16 / 35 | 0.918 / 0.849 / 0.900 | 0.51 / 0.28 / 0.30 | 5: large mean wait on every seed, medium on seed 1, Jain on seed 2 |
| SR-4L12-NS | 271 / 33 / 221 | 0.908 / 0.847 / 0.890 | 0.49 / 0.37 / 0.45 | 1: seed 2, Jain (0.373 against 0.436) |
| SR-4L8-NS | 258 / 42 / 213 | 0.909 / 0.847 / 0.889 | 0.47 / 0.44 / 0.50 | 0 |

- **Utilization never drops by a point.**
- **The overall mean wait falls under every SR policy,** because it is set by the small jobs.
  Under SR-4, SR-4L12 and SR-M4 the large jobs pay for it: their mean wait is 1.9–6.4 h, against
  B1's 0.8–1.6 h.
- **SR-4L8-NS fails no guard on any seed.** Its large mean wait is within 25% of B1's
  (83 / 58 / 86 min against 94 / 50 / 70).

### 3.4 Over all classes

The geometric mean, over the three seeds, of each class's tail as a multiple of B1's, and the
score over all nine pairs of seed and class:

| Policy | Small | Medium | Large | Score | Guard failures |
|---|---|---|---|---|---|
| W2 | 1.03 | 0.88 | 1.04 | 0.98 | 0 |
| W2-NS | 0.96 | 0.81 | 1.20 | 0.98 | 2 |
| SR-4 | 0.41 | 0.55 | 1.69 | 0.72 | 7 |
| SR-4L12 | 0.71 | 0.39 | 2.60 | 0.90 | 7 |
| SR-M4 | 0.46 | 0.41 | 4.15 | 0.92 | 5 |
| SR-4L12-NS | 0.91 | 0.35 | 1.29 | 0.74 | 1 |
| **SR-4L8-NS** | 0.91 | 0.37 | 1.11 | **0.72** | **0** |

The score averages the classes, so it can hide a class made worse: SR-4 scores as low as
SR-4L8-NS, with its large tail 1.7 times B1's and 7 guard failures.

## 4. Conclusion

**No.** On `R-0405`, none of the seven policies improves starvation over B1 on every seed.
- **SR-4L8-NS is the best result.** It improves on two seeds of three with no guard failure:
  - it cuts the medium tail by 60–69%;
  - no medium job waits over 8 h, against B1's 100;
  - it cuts the small tail by 11–18% on the two saturated seeds;
  - but on seed 3, four large jobs of one account (account013, promoted at 8.2 h) set the large
    tail at 10.0 h against 6.4 h.
- **The wait-time weights, W2, add little to B1 here:** better on one seed, worse on one.
- **Selective reservations as first specified (SR-4, SR-4L12, SR-M4) trade the large class for
  the others.** Holding back every unpromoted job's reservation shortens the small and medium
  tails and lengthens the large one on every seed.
- **What helped most was letting medium and large jobs keep their reservations** while
  promotion moves a starving job to the front (the `-NS` SR policies).

## 5. Limitations

- **One window.** `R-0405` is one week of one trace. On two of its seeds, the small class's
  tail mostly measures one account held back by fair share.
- **B1 has one run per seed.** Its run-to-run spread is not measured; W2's seed-1 spread stands
  in for it.
- **The `-NS` policies and the 8 h large threshold were chosen after the first results on this
  same window.** SR-4L8-NS's two good seeds are not an independent test; it needs a window it
  has not seen.
- **A small large class.** 118–146 measured large jobs per seed, so the large tail is the mean
  of its 5 longest waits, and a few jobs of one account can set it.
- **The policy hook was on only in the SR runs.** B1, W2 and W2-NS ran without it.
- **The simulator** (UB Slurm Simulator, Slurm 23.11) does not model requeue or suspend, and the
  runs carry its known small timing issues (`sim/README.md`).

## 6. Reproducing and files

From `ver_0.3/`, with the simulator image built as in REPORT.md §8:

```
.venv/bin/python -m workloads.replay R-0405 --seeds 1 2 3
.venv/bin/python -m sim.batch --config config/evaluation_sr_test_R0405.yaml --workloads all \
    --with-repeats --parallel 10
.venv/bin/python -m evaluation.metrics --config config/evaluation_sr_test_R0405.yaml --collect
.venv/bin/python -m evaluation.sr_tests                     # comparison.json (against_baseline)
.venv/bin/python -m evaluation.figures_b1                   # fig_vs_b1.png
```

| What | File |
|---|---|
| Policies and runs | `config/evaluation_sr_test_R0405.yaml`, `config/triggers_SR.yaml`, `config/triggers_SR_M4.yaml`, `config/priority/` |
| Metrics per run | `results/phase6/metrics_R0405.csv`, `accounts_R0405.csv` |
| Verdicts against B1, extras | `results/phase6/comparison.json` (`against_baseline`, `scores.B1`, `extras`) |
| Figure | `results/phase6/fig_vs_b1.png`, by `evaluation/figures_b1.py` |
| Design and full results | SPEC §11; [REPORT.md](REPORT.md) §5 |
