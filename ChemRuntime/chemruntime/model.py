import hashlib
import json
import os
import sys
import tempfile
from io import StringIO
from pathlib import Path
from typing import Literal

import numpy as np
from ase.io import read
from pydantic import BaseModel, ConfigDict, Field, model_validator

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.getenv("CHEM_DATA", Path.home() / "process/ChemRuntime")).resolve()
PREFIX = Path(sys.prefix)
TASKS = {
    "rdkit": ["conformer"],
    "xtb": ["singlepoint", "optimize"],
    "pyscf": ["rhf"],
    "crest": ["search"],
    "packmol": ["pack"],
    "gromacs": ["water_em", "argon_regression"],
    "openbabel": ["convert"],
    "openmm": ["oscillator"],
    "orca": ["singlepoint"],
    "gaussian": ["singlepoint"],
    "multiwfn": ["analysis"],
}
METHOD = {
    "rdkit": "ETKDGv3",
    "xtb": "GFN2-xTB",
    "crest": "GFN2-xTB/quick",
    "pyscf": "RHF/STO-3G",
    "packmol": "rigid packing",
    "gromacs": "SPC/steep",
    "openbabel": "XYZ to SDF",
    "openmm": "harmonic external potential",
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Resources(Strict):
    threads: int = Field(default=1, ge=1, le=64)
    memory_mb: int = Field(default=1024, ge=128, le=65536)
    timeout_s: int = Field(default=180, ge=1, le=86400)


class Job(Strict):
    schema_version: Literal[1] = 1
    engine: str
    task_type: str
    molecule_id: str | None = None
    geometry_id: str | None = None
    xyz: str | None = Field(default=None, max_length=500000)
    smiles: str | None = Field(default=None, max_length=2048)
    charge: int = Field(default=0, ge=-20, le=20)
    multiplicity: int = Field(default=1, ge=1, le=21)
    parameters: dict = Field(default_factory=dict)
    priority: int = Field(default=0, ge=-100, le=100)
    resources: Resources = Field(default_factory=Resources)

    @model_validator(mode="after")
    def check(self):
        if self.task_type not in TASKS.get(self.engine, []):
            raise ValueError("未知引擎或任务类型")
        geometry = self.engine in {"pyscf", "xtb", "crest", "openbabel", "packmol"}
        if geometry != bool(self.xyz) or (self.engine == "rdkit") != bool(self.smiles):
            raise ValueError("检查 xyz / smiles 输入与引擎")
        if self.engine != "openmm" and self.parameters:
            raise ValueError("此方法使用固定参数")
        if self.engine == "openmm" and (
            self.parameters.keys() - {"platform"}
            or self.parameters.get("platform", "CPU") not in ("CPU", "OpenCL")
        ):
            raise ValueError("未知 OpenMM 平台")
        if self.engine not in {"xtb", "crest", "pyscf"} and (
            self.charge,
            self.multiplicity,
        ) != (0, 1):
            raise ValueError("该模板不接受电荷或自旋设置")
        if self.engine == "pyscf" and self.multiplicity != 1:
            raise ValueError("RHF 需要闭壳层单重态")
        if geometry:
            lines = self.xyz.strip().splitlines()
            if len(lines) < 3 or int(lines[0]) != len(lines) - 2:
                raise ValueError("需要单帧 XYZ")
            atoms = read(StringIO(self.xyz), format="xyz")
            if min(atoms.numbers) < 1 or not np.isfinite(atoms.positions).all():
                raise ValueError("无效元素或坐标")
            if self.engine in {"pyscf", "xtb", "crest"}:
                electrons = sum(atoms.numbers) - self.charge
                spin = self.multiplicity - 1
                if electrons < spin or (electrons - spin) % 2:
                    raise ValueError("电子数与自旋不符")
        if self.smiles:
            from rdkit import Chem

            mol = Chem.MolFromSmiles(self.smiles)
            if mol is None:
                raise ValueError("无效 SMILES")
            if Chem.GetFormalCharge(mol) != self.charge or any(
                a.GetNumRadicalElectrons() for a in mol.GetAtoms()
            ):
                raise ValueError("此构象模板需要中性闭壳层 SMILES")
        return self


def write_json(path, obj):
    with tempfile.NamedTemporaryFile(
        dir=path.parent, prefix=".writing-", mode="w", delete=False
    ) as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.write("\n")
        temp = Path(f.name)
    temp.replace(path)
