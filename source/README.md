# Slurm starvation simulations on `R-0405`

Runs a simulated Slurm cluster under different scheduling policies, on one week of a real
cluster's job trace (5–11 April 2024, thinned to 1 job in 28), and measures how long the jobs
of each size class wait.

This folder has everything it needs: it can be copied anywhere and used on its own. The code
and workloads are the project's as of commit `b013519`. Comments that cite SPEC or PLAN refer to
the project's own documents, which are not needed to run anything.

## What you need

- Linux on x86-64 (tested on Linux Mint 22.3, which is based on Ubuntu 24.04)
- Docker, usable without `sudo`
- Python 3.10 to 3.13, with `venv`
- `git` and internet access for the setup
- About 5 GB of disk for the simulator image, then 0.3 GB per run

Keep the folder on a local disk: Docker often cannot hand files over on a network home folder.

## Set up

From this folder:

```bash
./setup.sh
```

It creates a Python environment in `.venv/`, downloads the simulator's source at fixed
commits, builds the image `slurmsim:v03` (about 5 minutes on a 32-core machine) and runs a
quick test of 36 jobs.

If you were given `slurmsim-v03-image.tar.gz` (0.7 GB), load it instead of building. It is the exact
image behind the project's published results:

```bash
./setup.sh --image path/to/slurmsim-v03-image.tar.gz
```

## Run simulations

One policy on one workload:

```bash
.venv/bin/python -m sim.batch --config config/evaluation_sr_test_R0405.yaml --workloads R-0405-s1 --policies SR-4L8-NS
```

Three policies on all three seeds, nine at once:

```bash
.venv/bin/python -m sim.batch --config config/evaluation_sr_test_R0405.yaml --workloads all --policies B1,W2,SR-4L8-NS --parallel 9
```

- **Time:** 1¾ to 2 hours a run, with 5 to 13 at once on a 32-core machine.
- **Memory:** 2 GB a run. Choose `--parallel` by this; a run uses less than half a core.
- **Stopping and resuming:** give the same command again. Finished runs are skipped.
- **Everything the project ran on `R-0405`:** `--workloads all --with-repeats` without `--policies`, 38 runs.

Two runs with the same inputs differ a little, because the simulator's timing is not exactly
repeatable. Compare policies over several seeds and repeats.

### Workloads

They are in `workloads/traces/`. Each real one has a 12-hour lead-in before its measured days and
a 24-hour lead-out after them.

| Workload | Jobs | Measured days | Time a run |
|---|---|---|---|
| `R-0405-s1`, `-s2`, `-s3` | about 43,000 each | 5–11 April 2024; each seed draws different jobs | 1¾ to 2 hours |
| `R-0303-s1` | 23,606 | 3–4 March 2024 | about 45 minutes, 1.2 GB of memory |
| `smoke-s1` | 36 | The quick test `setup.sh` runs | under a minute |

`R-0303-s1` is the shorter choice for trying something out. Name it yourself, since `all` means the
three `R-0405` workloads:

```bash
.venv/bin/python -m sim.batch --config config/evaluation_sr_test_R0405.yaml --workloads R-0303-s1 --policies SR-4L8-NS
```

### Policies

B1 is the base; the others change it as listed. Jobs are small (up to 4 cores and 17.75 GB),
medium (up to 16 cores and 71 GB) or large.

| Policy | What it does |
|---|---|
| `B1` | Slurm's documented example weights; fair share decides most of the order |
| `W2` | Waiting time counts as much as fair share after 8 hours |
| `W2-NS` | `W2`, and small jobs never hold a reservation |
| `SR-4` | Only jobs that waited 4 hours may hold a reservation, and they go to the front |
| `SR-4L12` | `SR-4`, but medium jobs at 4 hours, large at 12, small never |
| `SR-M4` | `SR-4` for medium jobs only |
| `SR-4L12-NS` | `SR-4L12`'s move to the front; medium and large jobs may always reserve, small never |
| `SR-4L8-NS` | `SR-4L12-NS` with large jobs at 8 hours |

## Results

Each run gets a folder, `results/phase6/runs/<workload>/<policy>/`:

| File | What |
|---|---|
| `done.json` | Whether the run passed its checks, with its time and memory |
| `out/slurm_acct.out` | Every job's submit, start and end times (Slurm's `sacct`) |
| `out/slurmctld.log` | The scheduler's log |
| `policy/controller.jsonl` | SR policies: every promotion decision |

To get one table of waits, tail waits, utilization and fairness for all finished runs:

```bash
.venv/bin/python -m evaluation.metrics --config config/evaluation_sr_test_R0405.yaml --collect
```

It writes `results/phase6/metrics_R0405.csv`, and `accounts_R0405.csv` by account.

The table leaves out `R-0303-s1`. To get the same numbers for a single `R-` run, as JSON:

```bash
.venv/bin/python -m evaluation.metrics --config config/evaluation_sr_test_R0405.yaml results/phase6/runs/R-0303-s1/SR-4L8-NS R-0303-s1
```

`wait_tail_h_small`, `_medium` and `_large` are the starvation measure: the mean wait, in hours,
of the longest-waiting 1% of each class's jobs.

## Change something

- **A policy:** add an entry under `policies` in `config/evaluation_sr_test_R0405.yaml`. The
  thresholds are `promote_after_s`, in seconds; `SR-4L8-NS` shows how to override them.
- **Priority weights:** `config/priority/<name>.conf`, named by a policy's `priority`.
- **The cluster:** `config/clusters.yaml`. These workloads were built for `htc32`.

The folder is mounted into each container, so none of these needs a new image. Only
`sim/Dockerfile` and `sim/patches/` do (`./setup.sh --rebuild`).

## If something fails

- **A run says `ok=False`:** read `problems` in its `done.json`, then its `run.log`. A failed run
  is tried once more by itself, and the first attempt is kept as `<policy>.attempt1`.
- **A run was interrupted:** give the command again; it starts that run over.
- **A folder under `results/` cannot be deleted:** its container was killed before handing it
  back. Giving the run's command again fixes it, or:
  `docker run --rm -v "$PWD":/work --entrypoint chown slurmsim:v03 -R --reference=/work/sim /work/results`

## Sources and licenses

`NOTICE.md` has the full terms.

- **Job trace:** the workloads are adapted from the CC-IN2P3 2024 Workload Dataset (Guillaume
  Cochard and Bertrand Simon, <https://doi.org/10.5281/zenodo.18668107>), licensed under
  [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Keep this credit if you pass them
  on. The jobs were filtered, thinned to 1 in 28 and converted to simulator events.
- **Simulator:** the UB Slurm Simulator, <https://github.com/ubccr-slurm-simulator>, which
  `setup.sh` downloads. `slurm_simulator` is Slurm 23.11, under the GPL version 2 or later, and
  so is this project's patch to it, `sim/patches/policy_hook.patch`.
- **The image:** it contains a copy of `slurm_sim_tools`, which states no license. Do not
  publish the image without its authors' permission.
