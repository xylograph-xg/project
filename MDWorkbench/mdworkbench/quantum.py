import numpy as np
from rdkit import Chem
from scipy.cluster.hierarchy import cut_tree, linkage
from scipy.spatial.distance import pdist, squareform

from .analysis import acf, mic, orientation, uniform, whole
from .common import fresh, save, sha


def choose(times, shapes, options, frame_indices):
    method = options["method"]
    if method == "frames":
        indices = [frame_indices.index(i) for i in options["frames"]]
    elif method == "interval":
        interval = options["interval_ps"]
        if interval <= 0:
            raise ValueError("时间间隔必须为正")
        indices = [0]
        for i, t in enumerate(times):
            if t - times[indices[-1]] >= interval - 1e-9:
                indices.append(i)
    else:
        count = options["count"]
        if not 1 <= count <= len(times):
            raise ValueError("采样数无效")
        if method == "random":
            indices = np.random.default_rng(options["seed"]).choice(
                len(times), count, replace=False
            )
        elif method == "cluster":
            if len(times) == 1:
                return [0]
            if shapes.shape[1] == 0:
                raise ValueError("构象聚类需要至少两个原子")
            tree = linkage(shapes, method="average", metric="euclidean")
            labels = cut_tree(tree, n_clusters=count).ravel()
            indices = []
            for label in np.unique(labels):
                members = np.flatnonzero(labels == label)
                costs = squareform(pdist(shapes[members])).sum(axis=1)
                indices.append(members[np.argmin(costs)])
        else:
            raise ValueError("未知采样方法")
    if not len(indices) or len(set(indices)) != len(indices):
        raise ValueError("需要非空且唯一的采样帧")
    return sorted(map(int, indices))


def molecule(f, ids, bonds=None):
    if bonds is None and f.boxes is not None:
        group = f.universe.atoms[ids]
        local = {v: i for i, v in enumerate(ids)}
        bonds = [
            (local[a], local[b])
            for a, b in group.bonds.indices
            if a in local and b in local
        ]
    return np.array(
        [
            whole(p[ids], None if f.boxes is None else f.boxes[i], bonds)
            for i, p in enumerate(f.coordinates)
        ]
    )


def extract(f, spec):
    ids = f.ids(spec["selection"])
    atoms = f.universe.atoms[ids]
    if hasattr(atoms, "molnums"):
        labels = np.unique(atoms.molnums)
        if len(labels) != 1 or len(ids) != sum(f.universe.atoms.molnums == labels[0]):
            raise ValueError("需要选择一个完整的目标分子")
    symbols = spec.get("elements")
    if symbols is None:
        symbols = atoms.elements.tolist()
    if (
        len(symbols) != len(ids)
        or not spec["state_source"].strip()
        or not spec["sampling_basis"].strip()
    ):
        raise ValueError("缺少映射、电子态或采样依据")
    charge, mult = spec["charge"], spec["multiplicity"]
    if hasattr(atoms, "charges") and abs(sum(atoms.charges) - charge) > 1e-3:
        raise ValueError("电子态与轨迹拓扑分子电荷不一致")
    if hasattr(atoms, "elements") and list(atoms.elements) != list(symbols):
        raise ValueError("元素映射与拓扑不符")
    electrons = (
        sum(Chem.GetPeriodicTable().GetAtomicNumber(s) for s in symbols) - charge
    )
    if (
        type(charge) != int
        or type(mult) != int
        or not 1 <= mult <= electrons + 1
        or (electrons - mult + 1) % 2
    ):
        raise ValueError("电荷与多重度不相容")
    x = molecule(f, ids, spec.get("bonds"))
    features = np.array([pdist(p) for p in x])
    chosen = choose(f.times, features, spec["sampling"], f.provenance["frame_indices"])
    out = fresh("quantum")
    frames = []
    for i in chosen:
        frame = f.provenance["frame_indices"][i]
        path = out / f"frame-{frame}.xyz"
        rows = [
            f"{s} {a:.8f} {b:.8f} {c:.8f}" for s, (a, b, c) in zip(symbols, x[i] * 10)
        ]
        path.write_text(
            "\n".join([str(len(ids)), f"frame {frame} | angstrom", *rows]) + "\n"
        )
        environment = []
        if "neighbor_radius_nm" in spec:
            radius = spec["neighbor_radius_nm"]
            if radius <= 0:
                raise ValueError("邻域半径必须为正")
            all_atoms = f.universe.atoms
            box = None if f.boxes is None else f.boxes[i]
            if box is not None and radius > min(box) / 2:
                raise ValueError("邻域半径超过半盒")
            center = np.average(x[i], axis=0, weights=atoms.masses)
            for label in np.unique(all_atoms.molnums):
                group = all_atoms[all_atoms.molnums == label]
                if np.intersect1d(ids, group.indices).size:
                    continue
                # Reject distant groups only after finding their whole-molecule COM.
                local = {v: j for j, v in enumerate(group.indices)}
                bonds = [
                    (local[a], local[b])
                    for a, b in group.bonds.indices
                    if a in local and b in local
                ]
                p = whole(f.coordinates[i, group.indices], box, bonds)
                com = np.average(p, axis=0, weights=group.masses)
                delta = mic(com - center, box)
                if np.linalg.norm(delta) <= radius:
                    environment.append(
                        {
                            "molnum": int(label),
                            "indices": group.indices.tolist(),
                            "elements": group.elements.tolist(),
                            "angstrom": ((p - com + center + delta) * 10).tolist(),
                        }
                    )
        frames.append(
            {
                "molecule_id": spec["molecule_id"],
                "geometry_id": "xyz-sha256:" + sha(path),
                "frame_index": frame,
                "simulation_time_ps": float(f.times[i]),
                "xyz": path.name,
                "atom_map_zero_based": ids.tolist(),
                "environment": environment,
            }
        )
    try:
        uniform(f.times)
        if "correlation_axis" in spec:
            axis = spec["correlation_axis"]
            observable = orientation(
                x[:, axis["local_indices"]], axis["reference"], "axis"
            )["cos2"]
            independence = acf(observable)
            independence["observable"] = (
                "所选分子轴与参考方向夹角的 cos²；仅适用于该观测量"
            )
        else:
            independence = acf(features[:, 0])
            independence["observable"] = "首对原子的分子内距离；仅适用于该观测量"
    except (ValueError, IndexError):
        independence = {"status": "无法由当前内坐标估计独立样本数"}
    save(
        out / "packet.json",
        {
            "status": "GEOMETRY_EXPORT",
            "coordinate_unit": "angstrom",
            "pbc_method": "按键重建，邻域按质心取最近镜像",
            "method": spec,
            "provenance": f.provenance,
            "frames": frames,
            "independence": independence,
        },
    )
    save(
        out / "quantumlab-inputs.json",
        {
            "inputs": [
                {"file": r["xyz"], "charge": charge, "multiplicity": mult}
                for r in frames
            ],
            "steps": [],
        },
    )
    return out
