"""The package for other machines (package/build_package.py in the repository's top folder, PLAN 6.11)."""
import ast
import importlib.util
import re
import tarfile
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("build_package", ROOT.parent / "package" / "build_package.py")
bp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bp)
LOCAL = ("sim", "controller", "workloads", "evaluation")
PIP = {"numpy", "pandas", "yaml", "pyarrow"}


def packaged() -> set[str]:
    return {p.relative_to(ROOT).as_posix() for g in bp.FILES for p in ROOT.glob(g)}


def imports(path: Path) -> set[str]:
    out = set()
    for n in ast.walk(ast.parse(path.read_text())):
        if isinstance(n, ast.ImportFrom) and n.module:
            out |= {n.module, *(f"{n.module}.{a.name}" for a in n.names)}
        elif isinstance(n, ast.Import):
            out |= {a.name for a in n.names}
    return out


def test_every_packaged_module_finds_its_imports_in_the_package():
    import sys
    files = packaged()
    for f in sorted(x for x in files if x.endswith(".py")):
        for mod in imports(ROOT / f):
            if mod.split(".")[0] in LOCAL:
                src = mod.replace(".", "/") + ".py"
                assert src in files or not (ROOT / src).exists(), f"{f} imports {mod}, not packaged"
            elif "." not in mod:
                assert mod in sys.stdlib_module_names or mod in PIP, f"{f} needs {mod}"


def test_every_policy_has_its_settings_in_the_package():
    files = packaged()
    for cfg in (ROOT / bp.CONFIG, bp.HERE / "smoke.yaml"):
        for name, pol in yaml.safe_load(cfg.read_text())["policies"].items():
            assert f"config/priority/{pol['priority']}.conf" in files, name
            if pol["kind"] == "adaptive":
                assert f"config/{pol['triggers']}" in files, name


def test_setup_uses_the_commits_the_simulator_notes_pin():
    notes, setup = (ROOT / "sim/README.md").read_text(), (bp.HERE / "setup.sh").read_text()
    for repo in ("slurm_simulator", "slurm_sim_tools"):
        commit = re.search(rf"fetch {repo} ([0-9a-f]{{40}})", setup).group(1)
        assert f"git -C third_party/{repo} checkout {commit}" in notes


def test_smoke_jobs_get_a_size_qos():
    lines = bp.smoke_events((ROOT / "sim/smoke/events.txt").read_text()).splitlines()
    assert len(lines) == 36 and not any(" -q normal " in l for l in lines)
    assert " -n 32 " in lines[0] and " -q large " in lines[0]


def test_package_is_complete_and_repeatable(tmp_path):
    try:
        bp.contents()
    except FileNotFoundError as e:
        pytest.skip(f"workloads not built: {e}")
    n = bp.write_package(tmp_path / "a.tar.gz", "test", 0)
    bp.write_package(tmp_path / "b.tar.gz", "test", 0)
    assert (tmp_path / "a.tar.gz").read_bytes() == (tmp_path / "b.tar.gz").read_bytes()
    with tarfile.open(tmp_path / "a.tar.gz") as tar:
        names = tar.getnames()
        assert len(names) == n and all(x.startswith(f"{bp.TOP}/") for x in names)
        assert tar.getmember(f"{bp.TOP}/setup.sh").mode == 0o755
        # the trace's credit (CC BY 4.0) and the patch's license (GPL) go with them
        assert {f"{bp.TOP}/NOTICE.md", f"{bp.TOP}/sim/patches/COPYING"} <= set(names)
        assert tar.getmember(f"{bp.TOP}/sim/run_sim.sh").mode == 0o755
