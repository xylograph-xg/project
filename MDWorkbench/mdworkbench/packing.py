import json
import shutil
from pathlib import Path

import numpy as np
from rdkit import Chem
from scipy.spatial import cKDTree
from scipy.spatial.distance import pdist

from .common import fresh, run, save, sha

ANGSTROM_PER_NM = 10.0
NA = 6.02214076e23


def composition(weights, masses, total, basis, density):
    w, m = (np.asarray(x, float) for x in (weights, masses))
    if (
        w.ndim != 1
        or w.shape != m.shape
        or not w.size
        or type(total) != int
        or total < 1
        or not np.isfinite(np.r_[w, m, density]).all()
        or density <= 0
        or np.any(m <= 0)
        or np.any(w < 0)
        or w.sum() <= 0
    ):
        raise ValueError("组成、质量、总数或密度无效")
    if basis not in ("number_ratio", "mole_fraction", "mass_fraction"):
        raise ValueError("未知组成基准")
    if basis.endswith("fraction") and not np.isclose(w.sum(), 1):
        raise ValueError("分数和必须为 1")
    n = w / m if basis == "mass_fraction" else w
    x = n / n.sum()
    target_mass = x * m / (x @ m)
    counts = np.floor(total * x).astype(int)
    counts[
        np.argsort(-(total * x - counts), kind="stable")[: total - counts.sum()]
    ] += 1
    actual_mass = counts * m / (counts @ m)
    return {
        "counts": counts.tolist(),
        "target_mole": x.tolist(),
        "actual_mole": (counts / total).tolist(),
        "delta_mole": (counts / total - x).tolist(),
        "target_mass": target_mass.tolist(),
        "actual_mass": actual_mass.tolist(),
        "delta_mass": (actual_mass - target_mass).tolist(),
        "initial_density_target_g_cm3": density,
        "cube_nm": float((counts @ m / NA / density * 1e21) ** (1 / 3)),
    }


def xyz(path):
    rows = path.read_text().splitlines()
    records = [line.split() for line in rows[2:]]
    if (
        int(rows[0]) != len(records)
        or not records
        or any(len(row) != 4 for row in records)
    ):
        raise ValueError("需要单帧 XYZ")
    elements = [r[0] for r in records]
    table = Chem.GetPeriodicTable()
    if any(table.GetAtomicNumber(e) < 1 for e in elements):
        raise ValueError("未知元素")
    coords = np.array([r[1:] for r in records], float)
    if not np.isfinite(coords).all():
        raise ValueError("坐标无效")
    return elements, coords


def pack(config, seed=None):
    path = Path(config).resolve()
    c = json.loads(path.read_text())
    groups = c["components"]
    report = composition(
        [g["weight"] for g in groups],
        [g["mass_g_mol"] for g in groups],
        c["total"],
        c["basis"],
        c["initial_density_g_cm3"],
    )
    box = np.asarray(c.get("box_nm", [report["cube_nm"]] * 3), float)
    tol = float(c["tolerance_A"])
    if (
        box.shape != (3,)
        or not np.isfinite(box).all()
        or min(box) <= 0
        or not np.isfinite(tol)
        or tol <= 0
    ):
        raise ValueError("盒子或容差无效")
    periodic = c["periodic"]
    if type(periodic) != bool:
        raise ValueError("periodic 必须是布尔值")
    seed = c["seed"] if seed is None else seed
    if type(seed) != int or seed < 1 or seed >= 2**31:
        raise ValueError("种子无效")
    out = fresh("pack")
    shutil.copyfile(path, out / "system.json")
    lines = [f"tolerance {tol}", "filetype xyz", "output packed.xyz", f"seed {seed}"]
    if periodic:
        lines.append("pbc " + " ".join(map(str, box * ANGSTROM_PER_NM)))
    expected, mols, regions, records = [], [], [], []
    for i, (g, n) in enumerate(zip(groups, report["counts"])):
        source = path.parent / g["structure"]
        elements, coords = xyz(source)
        mass = sum(Chem.GetPeriodicTable().GetAtomicWeight(e) for e in elements)
        if abs(mass - g["mass_g_mol"]) > 0.05 or not all(
            g[k] for k in ("source", "geometry_id", "molecule_id")
        ):
            raise ValueError("质量或来源信息不一致（当前只支持天然同位素质量）")
        name = f"component-{i}.xyz"
        shutil.copyfile(source, out / name)
        bounds = np.asarray(g.get("region_nm", [0, 0, 0, *box]), float)
        if (
            bounds.shape != (6,)
            or not np.isfinite(bounds).all()
            or np.any(bounds[:3] < 0)
            or np.any(bounds[3:] > box)
            or np.any(bounds[3:] <= bounds[:3])
        ):
            raise ValueError("区域越界")
        bounds *= ANGSTROM_PER_NM
        records.append(
            dict(
                **g,
                archive=name,
                sha256=sha(source),
                count=n,
                atom_count=len(coords),
                structure_check="元素、质量、有限坐标及输出顺序已核对",
            )
        )
        if n:
            inner = bounds + np.array([0.12] * 3 + [-0.12] * 3)
            if np.any(inner[3:] <= inner[:3]):
                raise ValueError("区域太薄")
            lines.extend(
                [
                    f"structure {name}",
                    f"number {n}",
                    "inside box " + " ".join(map(str, inner)),
                    "end structure",
                ]
            )
        for _ in range(n):
            mols.extend([len(regions)] * len(elements))
            regions.append(bounds)
            expected.extend(elements)
    deck = "\n".join(lines) + "\n"
    (out / "pack.inp").write_text(deck)
    with (out / "pack.inp").open() as stream:
        log = run(["packmol"], out, "pack.log", stdin_file=stream)
    elements, pos = xyz(out / "packed.xyz")
    if "Success!" not in log or elements != expected:
        raise ValueError("装箱未完成或组分顺序不符")
    offset = 0
    for record in records:
        _, template = xyz(out / record["archive"])
        reference = pdist(template)
        for _ in range(record["count"]):
            stop = offset + len(template)
            if not np.allclose(pdist(pos[offset:stop]), reference, rtol=0, atol=0.002):
                raise ValueError("输出分子内几何或原子映射不一致")
            offset = stop
    limits = np.array(regions)[mols]
    if np.any(pos < limits[:, :3] - 0.015) or np.any(pos > limits[:, 3:] + 0.015):
        raise ValueError("输出坐标越界")
    length = box * ANGSTROM_PER_NM
    tree = cKDTree(pos % length, boxsize=length) if periodic else cKDTree(pos)
    for a, b in tree.query_pairs(tol - 0.015):
        if mols[a] != mols[b]:
            raise ValueError("分子间距离小于容差")
    save(
        out / "report.json",
        {
            "status": "PACKED_GEOMETRY",
            "seed": seed,
            "box_nm": box.tolist(),
            "periodic": periodic,
            "components": records,
            "composition": report,
            "atoms": len(pos),
            "initial_box_density_g_cm3": sum(
                g["mass_g_mol"] * n for g, n in zip(groups, report["counts"])
            )
            / NA
            / np.prod(box)
            * 1e21,
        },
    )
    return out
