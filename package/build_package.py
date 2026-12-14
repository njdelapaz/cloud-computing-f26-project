"""Build the package that runs the R-0405 simulations on another machine (PLAN 6.11).

Usage, from ver_0.3/: .venv/bin/python ../package/build_package.py [--with-image] [--out DIR]

The code and workloads come from ver_0.3/; this folder adds the files a package has at its top.
Writes ver_0.3/dist/slurmsim-R0405-<commit>.tar.gz: the files below, the built R-0405 workloads, a
36-job smoke workload, and package/'s README.md, setup.sh and requirements.txt at the top.
The two third-party sources are not in it: setup.sh downloads them at their pinned commits.
--with-image also saves the simulator image the results came from, which a machine can load
instead of building its own (ver_0.3/dist/slurmsim-v03-image.tar.gz, about 0.7 GB).

ver_0.3/tests/test_package.py checks that FILES covers everything the packaged commands import.
"""
from __future__ import annotations

import argparse
import gzip
import io
import re
import shutil
import subprocess
import tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent / "ver_0.3"
TOP = "slurmsim-R0405"
IMAGE = "slurmsim:v03"
CONFIG = "config/evaluation_sr_test_R0405.yaml"
WORKLOADS = ["R-0405-s1", "R-0405-s2", "R-0405-s3"]

FILES = [                                       # globs, at the same paths in the package
    # the simulator image
    "sim/Dockerfile", "sim/Dockerfile.dockerignore", "sim/entrypoint.sh", "sim/patches/*",
    # prepare, run and check a simulation
    "sim/__init__.py", "sim/batch.py", "sim/prepare_run.py", "sim/cluster.py", "sim/check_run.py",
    "sim/run_sim.sh", "sim/etc/*.in",
    # the SR policies, run inside the container, and their checks
    "controller/__init__.py", "controller/policy.py", "controller/tick.py", "controller/replay.py",
    "controller/summarize.py",
    # metrics of finished runs
    "evaluation/__init__.py", "evaluation/metrics.py", "sim/runstats.py",
    # credits and licenses
    "NOTICE.md",
    # settings
    "config/clusters.yaml", "config/weights.yaml", "config/priority/[!.]*",
    "config/triggers_SR.yaml", "config/triggers_SR_M4.yaml", CONFIG,
]
TRACE_FILES = ["events.txt", "accounts.txt", "manifest.json", "jobs.parquet"]
EXTRA = {"README.md": "README.md", "setup.sh": "setup.sh", "requirements.txt": "requirements.txt",
         "smoke.yaml": "config/smoke.yaml"}      # package/<name> -> path in the package


def smoke_events(text: str) -> str:
    """sim/smoke's 36 jobs with a size QOS each, so that the quick test promotes some."""
    def qos(m: re.Match) -> str:
        cpus = int(re.search(r" -n (\d+) ", m.group(0)).group(1))
        size = "small" if cpus < 4 else "medium" if cpus < 16 else "large"
        return m.group(0).replace(" -q normal ", f" -q {size} ")
    return re.sub(r"^.*$", qos, text.rstrip("\n"), flags=re.M) + "\n"


def contents() -> dict[str, Path | bytes]:
    """Path in the package -> a file of this repository, or bytes."""
    out: dict[str, Path | bytes] = {}
    for pattern in FILES:
        found = sorted(p for p in ROOT.glob(pattern) if p.is_file())
        if not found:
            raise FileNotFoundError(pattern)
        out.update({p.relative_to(ROOT).as_posix(): p for p in found})
    for w in WORKLOADS:
        for f in TRACE_FILES:
            p = ROOT / "workloads" / "traces" / w / f
            if not p.exists():
                raise FileNotFoundError(f"{p}: build it with .venv/bin/python -m workloads.replay R-0405")
            out[f"workloads/traces/{w}/{f}"] = p
    out["workloads/traces/smoke-s1/events.txt"] = smoke_events((ROOT / "sim/smoke/events.txt").read_text()).encode()
    out["workloads/traces/smoke-s1/accounts.txt"] = ROOT / "sim/smoke/accounts.txt"
    out.update({dst: HERE / src for src, dst in EXTRA.items()})
    return out


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()


def version() -> str:
    """The commit, with -dirty when anything in ver_0.3/ or this folder differs from it."""
    return git("rev-parse", "--short", "HEAD") + ("-dirty" if git("status", "--porcelain", "--", ".", str(HERE)) else "")


def write_package(path: Path, ver: str, mtime: int) -> int:
    """The tar.gz; the same inputs give the same bytes. Returns the number of files."""
    files = {**contents(), "VERSION": f"{ver}\n".encode()}
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as raw, gzip.GzipFile("", "wb", mtime=mtime, fileobj=raw) as gz, \
            tarfile.open(fileobj=gz, mode="w") as tar:
        for name, src in sorted(files.items()):
            data = src if isinstance(src, bytes) else src.read_bytes()
            info = tarfile.TarInfo(f"{TOP}/{name}")
            info.size, info.mtime = len(data), mtime
            info.mode = 0o755 if name.endswith(".sh") else 0o644
            tar.addfile(info, io.BytesIO(data))
    return len(files)


def save_image(path: Path) -> None:
    with open(path, "wb") as f:
        save = subprocess.Popen(["docker", "save", IMAGE], stdout=subprocess.PIPE)
        zipper = [shutil.which("pigz") or "gzip", "-6"]
        subprocess.run(zipper, stdin=save.stdout, stdout=f, check=True)
        if save.wait():
            raise RuntimeError(f"docker save {IMAGE} failed")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--with-image", action="store_true", help=f"also save the {IMAGE} image")
    p.add_argument("--out", type=Path, default=ROOT / "dist")
    a = p.parse_args()
    ver = version()
    path = a.out / f"{TOP}-{ver}.tar.gz"
    n = write_package(path, ver, int(git("log", "-1", "--format=%ct")))
    print(f"{path}: {n} files, {path.stat().st_size / 1e6:.1f} MB")
    if a.with_image:
        img = a.out / "slurmsim-v03-image.tar.gz"
        save_image(img)
        print(f"{img}: {img.stat().st_size / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
