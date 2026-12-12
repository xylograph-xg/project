"""Register per-molecule MD snapshots supplied with an explicit topology."""

import math
from pathlib import Path

from rdkit import Chem, rdBase

from .identity import describe
from .store import encode


def import_md(reg, mid, path, locator, method, version):
    db = reg.db
    row = db.execute(
        "SELECT graph_key,status FROM molecules WHERE molecule_id=?", (mid,)
    ).fetchone()
    if row["status"] != "CHECKED" or not row["graph_key"]:
        raise ValueError("MD 归档需要已核验的分子身份")
    with Path(path).open("rb") as f:
        digest = reg.put_stream(f)
    src = reg.source(locator, digest)
    params = encode(
        dict(parser="RDKit " + rdBase.rdkitVersion, format="3D SDF", units="angstrom")
    )
    existing = db.execute(
        "SELECT id FROM calculation_records WHERE molecule_id=? AND source=? AND method=? AND version=? AND parameters=?",
        (mid, src, method, version, params),
    ).fetchone()
    if existing:
        return dict(collection=existing[0], reused=True)
    calc = db.execute(
        "INSERT INTO calculation_records(molecule_id,method,version,parameters,status,source) VALUES(?,?,?,?,?,?)",
        (mid, method, version, params, "IMPORTED", src),
    ).lastrowid
    count = 0
    with (reg.root / "objects" / digest[:2] / digest).open("rb") as f:
        for mol in Chem.ForwardSDMolSupplier(f, removeHs=False, sanitize=False):
            if (
                mol is None
                or describe(mol)["graph_key"] != row["graph_key"]
                or not mol.GetConformer().Is3D()
            ):
                raise ValueError(f"MD 帧 {count + 1} 缺失三维坐标或拓扑不符")
            if not all(
                math.isfinite(v)
                for xyz in mol.GetConformer().GetPositions()
                for v in xyz
            ):
                raise ValueError("坐标非有限值")
            gh = reg.put(Chem.MolToMolBlock(mol, forceV3000=True).encode())
            geom = db.execute(
                "INSERT INTO geometries(molecule_id,file_hash,format,stage,source,calculation) VALUES(?,?,'mol','md_sampled',?,?)",
                (mid, gh, src, calc),
            ).lastrowid
            db.execute(
                "INSERT INTO conformers(collection,geometry,method,status) VALUES(?,?,?,'SAMPLED')",
                (calc, geom, method),
            )
            count += 1
    if not count:
        raise ValueError("MD 文件无有效帧")
    return dict(collection=calc, frames=count)
