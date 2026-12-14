#!/bin/bash
# Set up the simulations on this machine: Python environment, simulator image, quick test.
#
#   ./setup.sh                 download the simulator's source and build the image
#   ./setup.sh --image FILE    load a saved image instead (slurmsim-v03-image.tar.gz)
#   options: --rebuild (build even if the image exists), --no-test (skip the quick test)
#
# The image is named slurmsim:v03; set SLURMSIM_IMAGE to use another name, here and for runs.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

IMAGE="${SLURMSIM_IMAGE:-slurmsim:v03}"
FILE="" REBUILD="" TEST=1
while [ $# -gt 0 ]; do
    case "$1" in
        --image) FILE="${2:?--image needs a file}"; shift ;;
        --rebuild) REBUILD=1 ;;
        --no-test) TEST="" ;;
        *) sed -n '2,8p' "$0"; exit 2 ;;
    esac
    shift
done
say() { printf '\n== %s\n' "$*"; }
die() { echo "setup: $*" >&2; exit 1; }

say "Checking this machine"
command -v docker >/dev/null || die "Docker is not installed"
docker info >/dev/null 2>&1 || die "this user cannot reach Docker; is it running, and are you in the docker group?"
[ "$(uname -m)" = x86_64 ] || echo "warning: only tested on x86_64; this is $(uname -m)"
PY=""
for p in python3 python3.13 python3.12 python3.11 python3.10; do
    if command -v "$p" >/dev/null && "$p" -c 'import sys; sys.exit(not (3, 10) <= sys.version_info[:2] <= (3, 13))'; then
        PY="$p"; break
    fi
done
[ -n "$PY" ] || die "needs Python 3.10 to 3.13"
echo "Docker and $($PY --version) found"

say "Python environment (.venv)"
[ -x .venv/bin/pip ] || { rm -rf .venv; "$PY" -m venv .venv; } || die "could not create .venv (on Ubuntu: apt install python3-venv)"
.venv/bin/pip install -q --disable-pip-version-check -r requirements.txt
chmod a+rx .                                  # the container's slurm user reads these
chmod -R a+rX sim controller config

fetch() {   # NAME COMMIT: one commit of the simulator project's repository
    local dir="third_party/$1"
    if [ "$(git -C "$dir" rev-parse --verify -q HEAD 2>/dev/null)" = "$2" ] && [ -e "$dir/.git" ]; then return; fi
    rm -rf "$dir"; git init -q "$dir"
    git -C "$dir" fetch -q --depth 1 "https://github.com/ubccr-slurm-simulator/$1.git" "$2"
    git -C "$dir" -c advice.detachedHead=false checkout -q FETCH_HEAD
    [ "$(git -C "$dir" rev-parse HEAD)" = "$2" ] || die "$1: got a different commit"
}

say "Simulator image ($IMAGE)"
if [ -n "$FILE" ]; then
    docker load -i "$FILE"
    docker image inspect "$IMAGE" >/dev/null 2>&1 || die "$FILE did not contain $IMAGE"
elif [ -z "$REBUILD" ] && docker image inspect "$IMAGE" >/dev/null 2>&1; then
    echo "already there; --rebuild builds it again"
else
    command -v git >/dev/null || die "git is needed to download the simulator's source"
    echo "downloading the source"
    fetch slurm_simulator f99a71eb2073266bba3869aa2a0ccd51c58c9bb7
    fetch slurm_sim_tools 21ba58d5b88b2a208a4b2db8b2b31c86d41a3847
    echo "building (several minutes)"
    DOCKER_BUILDKIT=1 docker build -f sim/Dockerfile -t "$IMAGE" .
fi

if [ -n "$TEST" ]; then
    say "Quick test (about a minute)"
    rm -rf results/smoke
    SLURMSIM_IMAGE="$IMAGE" .venv/bin/python -m sim.batch --config config/smoke.yaml --workloads all --parallel 2 \
        || die "the quick test failed; see results/smoke/runs/smoke-s1/*/run.log and done.json"
fi
say "Ready. README.md shows how to run the simulations."
