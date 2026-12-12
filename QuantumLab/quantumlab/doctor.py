import importlib
import platform
import shutil
import subprocess
import sys
from pathlib import Path


def inspect():
    out = dict(
        architecture=platform.machine(),
        python=sys.version,
        packages={},
        commands={},
        conda_builds={},
    )
    for pkg in (
        "pyscf",
        "rdkit",
        "ase",
        "cclib",
        "numpy",
        "scipy",
        "h5py",
        "geometric",
        "berny",
        "matplotlib",
    ):
        try:
            module = importlib.import_module(pkg)
            out["packages"][pkg] = getattr(
                module, "__version__", "imported; unknown version"
            )
        except ImportError as e:
            out["packages"][pkg] = str(e)
    for name in ("xtb", "crest", "orca", "g16", "g09", "Multiwfn"):
        exe = shutil.which(name)
        item = dict(path=exe)
        if exe and name in ("xtb", "crest"):
            r = subprocess.run(
                [exe, "--version"],
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=30,
            )
            item.update(
                version_lines=[
                    l.strip()
                    for l in r.stdout.splitlines()
                    if "version " in l.lower() or l.strip().startswith("crest ")
                ],
                exit_code=r.returncode,
                architecture=subprocess.check_output(
                    ["file", "-L", exe], text=True
                ).strip(),
            )
        out["commands"][name] = item
    for pkg in ("libxc-c", "libcint", "libopenblas", "liblapack", "cclib"):
        out["conda_builds"][pkg] = [
            p.stem for p in (Path(sys.prefix) / "conda-meta").glob(pkg + "-*.json")
        ]
    return out
