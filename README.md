# cloud-computing-f26-project

Simulates a Slurm cluster under different scheduling policies, on one week of a real cluster's
job trace, to see which policies keep jobs from waiting too long.

## What you need

- Linux on x86-64
- Docker, usable without `sudo`
- Python 3.10 to 3.13 with `venv`, plus `git` and `curl`
- Internet access, and about 8 GB of free disk

## Setup

**1. Get the project.**

```bash
git clone https://github.com/njdelapaz/cloud-computing-f26-project.git
cd cloud-computing-f26-project/ver_0.3
```

**2. Install the Python packages.**

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

**3. Download the job trace.** Only April and May 2024 are needed: 150 MB to download, 1 GB unpacked.

```bash
mkdir -p dataset
for m in 04 05; do curl -L "https://zenodo.org/records/18668107/files/$m.tsv.tar.gz?download=1" | tar xz -C dataset; done
```

**4. Build the workloads and the simulation package.**

```bash
.venv/bin/python -m workloads.replay R-0405 --seeds 1 2 3
.venv/bin/python ../package/build_package.py
```

**5. Unpack the package and set it up.** `setup.sh` downloads the simulator's source, builds its
Docker image and runs a quick test, about 5 minutes on a 32-core machine.

```bash
tar xzf dist/slurmsim-R0405-*.tar.gz -C ~
cd ~/slurmsim-R0405
./setup.sh
```

It ends with "Ready" when the test has passed. If someone gave you the
`slurmsim-R0405-….tar.gz` file, skip steps 1 to 4.

## Run a simulation

From `~/slurmsim-R0405`, one policy on one workload, about 2 hours:

```bash
.venv/bin/python -m sim.batch --config config/evaluation_sr_test_R0405.yaml --workloads R-0405-s1 --policies SR-4L8-NS
```

The package's own [README](package/README.md) explains the policies, running several at once,
the results and what to do when something fails.

## What's in this repository

| Folder | What |
|---|---|
| `ver_0.3/` | The current version: code, settings, results and reports. Start with [REPORT_R0405.md](ver_0.3/REPORT_R0405.md) |
| `package/` | What builds the package in step 4. It does not run on its own |
| `ver_0.1/`, `ver_0.2/` | Earlier versions |

## Credits

The workloads and results are adapted from the CC-IN2P3 2024 Workload Dataset (Cochard & Simon,
[doi:10.5281/zenodo.18668107](https://doi.org/10.5281/zenodo.18668107)), licensed under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The simulator is the
[UB Slurm Simulator](https://github.com/ubccr-slurm-simulator).
[NOTICE.md](ver_0.3/NOTICE.md) has the full terms and what was changed.
