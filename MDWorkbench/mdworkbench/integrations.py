import json
import os
import shutil
import sqlite3
import subprocess
from pathlib import Path

from rdkit import Chem

from .common import ROOT, fresh, save, sha


def chem_reference():
    """Use only the public queue commands with an isolated queue."""
    cli = ROOT.parent / "ChemRuntime/chem"
    out = fresh("chem")
    spec = out / "job.json"
    save(spec, {"engine": "gromacs", "task_type": "water_em"})
    env = dict(os.environ, CHEM_DATA=str(out / "queue"), PYTHONDONTWRITEBYTECODE="1")

    def call(*args):
        return subprocess.check_output([cli, *args], env=env, text=True)

    job = call("submit", str(spec)).strip()
    call("work")
    record = json.loads(call("show", job))
    save(out / "receipt.json", record)
    if record["status"] != "SUCCEEDED":
        raise RuntimeError(f"ChemRuntime 任务失败 {out}")
    return out


def registry_geometry(name, geometry_id, root=None):
    """Query public show on a private consistent database snapshot."""
    root = Path(root or Path.home() / "process/MolRegistry")
    out = fresh("registry")
    with (
        sqlite3.connect(
            (root / "registry.sqlite").as_uri() + "?mode=ro", uri=True
        ) as source,
        sqlite3.connect(out / "registry.sqlite") as dest,
    ):
        source.backup(dest)
    cli = (
        shutil.which("molregistry") or Path.home() / "venv/MolRegistry/bin/molregistry"
    )
    record = json.loads(
        subprocess.check_output(
            [cli, "--root", out, "show", name],
            text=True,
            env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"),
        )
    )
    g = next((r for r in record["geometries"] if r["id"] == geometry_id), None)
    if not g or g["format"] != "mol":
        raise ValueError("无法定位登记的 MOL 构象")
    digest = g["file_hash"]
    source = root / "objects" / digest[:2] / digest
    if sha(source) != digest:
        raise ValueError("构象哈希不匹配")
    mol = Chem.MolFromMolBlock(source.read_text(), removeHs=False)
    if mol is None or not mol.GetConformer().Is3D():
        raise ValueError("无法读取三维构象")
    Chem.MolToXYZFile(mol, str(out / "geometry.xyz"))
    save(
        out / "component.json",
        {
            "molecule_id": record["molecule_id"],
            "geometry_id": geometry_id,
            "structure": "geometry.xyz",
            "mass_g_mol": record["molecular_weight"],
            "source": f"MolRegistry object {digest}",
            "registry_status": record["status"],
            "geometry_stage": g["stage"],
        },
    )
    return out
