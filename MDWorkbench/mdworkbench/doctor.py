import importlib
import platform
import shutil
import subprocess
from pathlib import Path

from .common import ROOT


def doctor():
    info = {"machine": platform.machine(), "python": platform.python_version()}
    for name in (
        "MDAnalysis",
        "mdtraj",
        "openmm",
        "rdkit",
        "numpy",
        "scipy",
        "matplotlib",
        "h5py",
    ):
        try:
            info[name] = importlib.import_module(name).__version__
        except (ImportError, OSError) as exc:
            info[name] = f"不可用 {exc}"
    for name, args in [
        ("gmx", ["--version"]),
        ("packmol", ["--version"]),
        ("obabel", ["-V"]),
    ]:
        exe = shutil.which(name)
        info[name] = None
        if exe:
            p = subprocess.run(
                [exe, *args],
                check=False,
                text=True,
                capture_output=True,
                stdin=subprocess.DEVNULL,
                timeout=15,
            )
            if name == "packmol":
                import re

                banner = re.search(r"Version\s+([0-9.]+)", p.stdout + p.stderr)
                if banner:
                    info[name] = {
                        "path": exe,
                        "version": banner[1],
                        "probe": "启动横幅；可执行性另由真实装箱检验",
                    }
                    continue
            info[name] = {
                "path": exe,
                "details": (p.stdout + p.stderr).strip(),
                "returncode": p.returncode,
            }
    info["VMD"] = shutil.which("vmd") or next(
        (str(p) for p in Path("/Applications").glob("*VMD*.app")), None
    )
    info["ChemRuntime"] = (ROOT.parent / "ChemRuntime/chem").is_file()
    info["MolRegistry"] = (Path.home() / "venv/MolRegistry/bin/molregistry").is_file()
    return info
