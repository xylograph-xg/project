import json
import math

from rdkit import Chem, rdBase
from rdkit.Chem import AllChem, rdMolAlign, TorsionFingerprints

from .store import encode


def store_conformer(
    reg, mid, calc, mol, cid, stage, parent, energy, unit, method, status
):
    digest = reg.put(Chem.MolToMolBlock(mol, confId=cid, forceV3000=True).encode())
    geom = reg.db.execute(
        """INSERT INTO geometries(molecule_id,file_hash,format,stage,calculation)
                           VALUES(?,?,'mol',?,?)""",
        (mid, digest, stage, calc),
    ).lastrowid
    return reg.db.execute(
        "INSERT INTO conformers(collection,geometry,parent,energy,unit,method,status) VALUES(?,?,?,?,?,?,?)",
        (calc, geom, parent, energy, unit, method, status),
    ).lastrowid


def generate(
    reg, mid, charge, multiplicity, count, seed, rms, iterations, torsion_tolerance=0.15
):
    if not (
        1 <= count <= 500
        and 0 <= seed < 2**31
        and 0 <= torsion_tolerance <= 1
        and 0 < rms < 10
        and 1 <= iterations <= 10000
    ):
        raise ValueError("构象数、种子、RMSD 或迭代次数超出范围")
    db = reg.db
    row = db.execute("SELECT * FROM molecules WHERE molecule_id=?", (mid,)).fetchone()
    if not row:
        raise ValueError("未知分子")
    params = dict(
        charge=charge,
        multiplicity=multiplicity,
        state="ground",
        count=count,
        seed=seed,
        rms_angstrom=rms,
        iterations=iterations,
        threads=1,
        max_symmetry_maps=4096,
        torsion_tolerance=torsion_tolerance,
        torsion_metric="unweighted RDKit TFD, equal maxDev, symmetry radius 2",
        pipeline_version=2,
    )
    src = reg.source("local conformer request", reg.put(encode(params).encode()))
    calc = db.execute(
        """INSERT INTO calculation_records(molecule_id,method,version,parameters,status,source)
                       VALUES(?,'ETKDGv3/MMFF94s',?,?,'STARTED',?)""",
        (mid, rdBase.rdkitVersion, encode(params), src),
    ).lastrowid

    def finish(status, reason):
        db.execute(
            "UPDATE calculation_records SET status=?,parameters=? WHERE id=?",
            (status, encode(params | {"result": reason}), calc),
        )
        return dict(collection=calc, status=status, detail=reason)

    if (
        not row["graph_key"]
        or row["status"] != "CHECKED"
        or charge is None
        or multiplicity is None
    ):
        return finish("PAUSED", "需要已核验的结构、显式基态电荷及多重度")
    if charge != row["formal_charge"] or multiplicity < 1:
        return finish("PAUSED", "输入电子态与登记不符")
    mol = Chem.AddHs(Chem.MolFromSmiles(row["isomeric_smiles"]))
    state_args = (mid, "ground", charge, multiplicity, src)
    ne = sum(a.GetAtomicNum() for a in mol.GetAtoms()) - charge
    if ne < multiplicity - 1 or (ne - multiplicity + 1) % 2:
        return finish("PAUSED", "电子数与多重度不相容")
    db.execute(
        "INSERT OR IGNORE INTO states(molecule_id,label,charge,multiplicity,source) VALUES(?,?,?,?,?)",
        state_args,
    )
    state = db.execute(
        "SELECT id FROM states WHERE molecule_id=? AND label=? AND charge=? AND multiplicity=? AND source=?",
        state_args,
    ).fetchone()[0]
    db.execute("UPDATE calculation_records SET state_id=? WHERE id=?", (state, calc))
    special = any(
        a.GetSymbol() not in ("H", "C", "N", "O", "F", "P", "S", "Cl", "Br", "I")
        for a in mol.GetAtoms()
    )
    if (
        multiplicity != 1
        or row["radicals"]
        or special
        or len(Chem.GetMolFrags(mol)) != 1
        or not AllChem.MMFFHasAllMoleculeParams(mol)
    ):
        return finish(
            "UNSUPPORTED", "仅支持单片段、闭壳层且具有完整 MMFF94s 参数的有机结构"
        )
    if any(s["status"] == "Unspecified" for s in json.loads(row["stereo"])):
        return finish("PAUSED", "潜在立体中心未指定")
    opts = AllChem.ETKDGv3()
    opts.randomSeed = seed
    opts.numThreads = 1
    ids = list(AllChem.EmbedMultipleConfs(mol, count, opts))
    if not ids:
        return finish("FAILED", "嵌入失败")
    parents = {
        cid: store_conformer(
            reg, mid, calc, mol, cid, "initial", None, None, None, "ETKDGv3", "EMBEDDED"
        )
        for cid in ids
    }
    scores = AllChem.MMFFOptimizeMoleculeConfs(
        mol, numThreads=1, maxIters=iterations, mmffVariant="MMFF94s"
    )
    heavy = Chem.RemoveHs(mol)
    maps = heavy.GetSubstructMatches(
        heavy, uniquify=False, useChirality=True, maxMatches=4097
    )
    maps = [list(enumerate(m)) for m in maps] if len(maps) <= 4096 else []
    torsions = TorsionFingerprints.CalculateTorsionLists(heavy)
    has_rotor = bool(torsions[0])

    def same_conformer(cid, other):
        rmsd = rdMolAlign.GetBestAlignmentTransform(heavy, heavy, cid, other, map=maps)[
            0
        ]
        if rmsd >= rms:
            return False
        if not has_rotor:
            return True
        tfd = TorsionFingerprints.GetTFDBetweenConformers(
            heavy, [cid], [other], useWeights=False
        )[0]
        return tfd <= torsion_tolerance

    kept = []
    converged = 0
    for cid, (code, energy) in sorted(zip(ids, scores), key=lambda item: item[1][1]):
        if code or not math.isfinite(energy):
            status = "UNCONVERGED"
        else:
            converged += 1
            duplicate = bool(maps) and any(same_conformer(cid, other) for other in kept)
            status = "DUPLICATE" if duplicate else ("KEPT" if maps else "MAPPING_LIMIT")
            if not duplicate:
                kept.append(cid)
        store_conformer(
            reg,
            mid,
            calc,
            mol,
            cid,
            "preoptimized",
            parents[cid],
            energy if math.isfinite(energy) else None,
            "kcal/mol",
            "MMFF94s",
            status,
        )
    status = (
        "DONE"
        if converged == count and maps
        else ("PARTIAL" if converged else "FAILED")
    )
    return finish(
        status, dict(embedded=len(ids), converged=converged, retained=len(kept))
    )
