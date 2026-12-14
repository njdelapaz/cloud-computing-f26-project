# cloud-computing-f26-project

Simulates a Slurm cluster under different scheduling policies, on one week of a real cluster's
job trace, to see which policies keep jobs from waiting too long.

## What you need

- Linux on x86-64
- Docker, usable without `sudo`
- Python 3.10 to 3.13 with `venv`, and `git`
- Internet access, and about 6 GB of free disk

## Setup

```bash
git clone https://github.com/njdelapaz/cloud-computing-f26-project.git
cd cloud-computing-f26-project/source
./setup.sh
```

`setup.sh` installs the Python packages, downloads the simulator's source, builds its Docker image
and runs a quick test. It takes about 5 minutes on a 32-core machine, and ends with "Ready" when
the test has passed.

Everything it needs is in `source/`. That folder can also be copied elsewhere and used on its own.

## Run a simulation

From `source/`, one policy on the shortest real workload, about 45 minutes:

```bash
.venv/bin/python -m sim.batch --config config/evaluation_sr_test_R0405.yaml --workloads R-0303-s1 --policies SR-4L8-NS
```

The results in the project's report come from `R-0405-s1`, `-s2` and `-s3`, about 2 hours a run.

[source/README.md](source/README.md) explains the workloads and policies, running several at once, the
results and what to do when something fails.

## What's in this repository

| Folder | What |
|---|---|
| `source/` | Everything needed to run the simulations: code, settings and workloads |
| `archive/ver_0.3/` | The project's working folder, with all its experiments and reports. Start with [REPORT_R0405.md](archive/ver_0.3/REPORT_R0405.md) |
| `archive/ver_0.1/`, `archive/ver_0.2/` | Earlier versions |

## Credits

The workloads and results are adapted from the CC-IN2P3 2024 Workload Dataset (Cochard & Simon,
[doi:10.5281/zenodo.18668107](https://doi.org/10.5281/zenodo.18668107)), licensed under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The simulator is the
[UB Slurm Simulator](https://github.com/ubccr-slurm-simulator).
[NOTICE.md](source/NOTICE.md) has the full terms and what was changed.
