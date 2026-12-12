"""Use ChemRuntime's public CLI and keep the queue and receipt inside the attempt."""

import json
import os
from pathlib import Path
import shutil
import subprocess

CHEM = Path(__file__).resolve().parents[2] / "ChemRuntime/chem"


def optimize(xyz, geometry, limits):
    queue = Path.cwd() / "runtime"
    env = os.environ | {
        "CHEM_DATA": str(queue),
        "CHEM_ENV": os.environ.get(
            "QUANTUMLAB_ENV", str(Path.home() / "venv/ChemRuntime/runtime")
        ),
    }
    spec = dict(
        engine="xtb",
        task_type="optimize",
        xyz=xyz,
        charge=geometry["charge"],
        multiplicity=geometry["multiplicity"],
        resources={k: limits[k] for k in ("threads", "timeout_s", "memory_mb")},
    )
    Path("runtime-input.json").write_text(json.dumps(spec))

    def chem(*args):
        return subprocess.check_output([str(CHEM), *args], env=env, text=True).strip()

    job = chem("submit", "runtime-input.json")
    chem("work")
    receipt = json.loads(chem("show", job))
    Path("runtime-receipt.json").write_text(json.dumps(receipt, indent=2))
    if receipt["status"] != "SUCCEEDED":
        raise RuntimeError(f"ChemRuntime {job}: {receipt['error']}")
    folder = queue / "jobs" / job
    for src, dest in [("stdout.log", "xtb.log"), ("xtbopt.xyz", "xtbopt.xyz")]:
        shutil.copyfile(folder / src, dest)
