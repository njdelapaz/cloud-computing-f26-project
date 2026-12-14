# Notices

What this project uses from others, and on what terms. It does not license the rest of the
project's own code.

## Job trace

> CC-IN2P3 2024 Workload Dataset, Guillaume Cochard and Bertrand Simon, 2026.
> <https://doi.org/10.5281/zenodo.18668107>, described in <https://arxiv.org/abs/2606.05914>.
> Licensed under CC BY 4.0, <https://creativecommons.org/licenses/by/4.0/>.

The workloads, and every result, figure and report made with them, are adapted from this
dataset. The authors have not endorsed them. What was changed:

- **Period:** only January to June 2024 was used.
- **Jobs:** only jobs that ran, on one node, without GPUs, within the simulated nodes' size and
  a 7-day limit.
- **Replay workloads (`R-…`):** a stretch of the trace in its own order, with each job kept by a
  seeded random draw (1 in 28 for `R-0405`). Jobs already running at the start keep only their
  remaining run time and limit.
- **Other workloads (`N`, `X`, `Y`, `D`, `T`):** jobs sampled from the trace, many of them moved
  in time.
- **Format:** converted to simulator events, with a size class added to each job. Accounts and
  users keep the dataset's anonymous names.

## Simulator

- **`slurm_simulator`**, <https://github.com/ubccr-slurm-simulator/slurm_simulator>, commit
  `f99a71eb`: Slurm with the UB simulator, under the GPL version 2 or later. Not included here;
  downloaded when the image is built.
- **`sim/patches/policy_hook.patch`**, this project's change to it, has the same license. The
  text is in `sim/patches/COPYING`.
- **`slurm_sim_tools`**, <https://github.com/ubccr-slurm-simulator/slurm_sim_tools>, commit
  `21ba58d5`: states no license (checked 2026-12-13). Not included here; downloaded when the
  image is built. A built simulator image contains a copy, so do not publish the image without
  its authors' permission.
