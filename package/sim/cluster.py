"""Simulated cluster definitions (config/clusters.yaml) and the nodes of a prepared run.

A cluster is one partition of node groups. prepare_run renders a cluster's lines into
slurm.conf; run_nodes reads them back from a run's slurm.conf, so later checks and statistics
use the cluster the run actually had.
"""
from __future__ import annotations

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "clusters.yaml"
DEFAULT = "sim16"


def load(name: str = DEFAULT, path: Path = CONFIG) -> dict:
    clusters = yaml.safe_load(Path(path).read_text())
    if name not in clusters:
        raise ValueError(f"unknown cluster {name!r}; known: {sorted(clusters)}")
    return clusters[name]


def expand(hostlist: str) -> list[str]:
    """'a[01-03,05],b1' -> ['a01', 'a02', 'a03', 'a05', 'b1'] (one bracket per name)."""
    out = []
    for part in re.findall(r"[^,\[]+(?:\[[^\]]*\])?", hostlist):
        m = re.fullmatch(r"([^\[]+)\[([^\]]+)\]", part)
        if not m:
            out.append(part)
            continue
        prefix, body = m.groups()
        for r in body.split(","):
            if "-" in r:
                lo, hi = r.split("-")
                out += [f"{prefix}{i:0{len(lo)}d}" for i in range(int(lo), int(hi) + 1)]
            else:
                out.append(prefix + r)
    return out


def nodes(name: str = DEFAULT) -> dict[str, tuple[int, int]]:
    """Node name -> (CPUs, memory MB) for a cluster in config/clusters.yaml."""
    return {n: (g["cpus"], g["mem_mb"]) for g in load(name)["nodes"] for n in expand(g["names"])}


def capacity(node_map: dict[str, tuple[int, int]]) -> tuple[int, int]:
    """Total CPUs and memory MB."""
    return (sum(c for c, _ in node_map.values()), sum(m for _, m in node_map.values()))


def conf_lines(name: str = DEFAULT) -> tuple[str, str]:
    """The comment and the NodeName and PartitionName lines for slurm.conf."""
    c = load(name)
    lines = [f"NodeName={g['names']} CPUs={g['cpus']} Sockets={g['sockets']} "
             f"CoresPerSocket={g['cores_per_socket']} ThreadsPerCore=1 RealMemory={g['mem_mb']} "
             "State=UNKNOWN" for g in c["nodes"]]
    names = ",".join(g["names"] for g in c["nodes"])
    lines.append(f"PartitionName=normal Nodes={names} Default=YES DefMemPerCPU=4000 "
                 "MaxTime=7-00:00:00 State=UP")
    return c["about"], "\n".join(lines)


def nodes_from_conf(text: str) -> dict[str, tuple[int, int]]:
    """Node name -> (CPUs, memory MB) from slurm.conf's NodeName lines."""
    out = {}
    for line in text.splitlines():
        if not line.startswith("NodeName="):
            continue
        kv = dict(f.split("=", 1) for f in line.split())
        for n in expand(kv["NodeName"]):
            out[n] = (int(kv["CPUs"]), int(kv["RealMemory"]))
    return out


def run_nodes(run_dir: Path) -> dict[str, tuple[int, int]]:
    """The nodes a prepared run has (its etc/slurm.conf); the default cluster if it has none."""
    conf = ROOT / run_dir / "etc" / "slurm.conf"
    found = nodes_from_conf(conf.read_text()) if conf.exists() else {}
    return found or nodes(DEFAULT)
