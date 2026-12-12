"""Small-trajectory reference implementations. Internal length nm, time ps."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.sparse.csgraph import connected_components

from .common import DATA, fresh, sha

VERSION = "1.0"


def mic(delta, box):
    return delta if box is None else delta - box * np.rint(delta / box)


@dataclass
class Frames:
    coordinates: np.ndarray
    times: np.ndarray
    boxes: np.ndarray | None
    universe: object
    provenance: dict

    def ids(self, selection):
        if isinstance(selection, list):
            ids = np.asarray(selection)
            if (
                ids.ndim != 1
                or ids.dtype.kind not in "iu"
                or len(set(ids)) != len(ids)
                or np.any(ids < 0)
                or np.any(ids >= len(self.universe.atoms))
            ):
                raise ValueError("需要有序、互异且有效的原子编号")
        else:
            ids = self.universe.select_atoms(selection).indices
        if not len(ids):
            raise ValueError(f"选择为空 {selection}")
        return ids


def read(topology, trajectory=None, start=None, stop=None, stride=1, periodic=True):
    import MDAnalysis as mda

    if stride < 1:
        raise ValueError("stride 必须为正")
    coordinate_path = Path(trajectory or topology).resolve()
    if coordinate_path.suffix.lower() in (
        ".xtc",
        ".trr",
    ) and not coordinate_path.is_relative_to(DATA):
        alias = fresh("reader") / ("input" + coordinate_path.suffix)
        alias.symlink_to(coordinate_path)
        coordinate_path = alias
    u = mda.Universe(str(topology), *([str(coordinate_path)] if trajectory else []))
    coords, times, boxes, indices = [], [], [], []
    static_format = Path(trajectory or topology).suffix.lower() in (".pdb", ".gro")
    if static_format and len(u.trajectory) > 1:
        raise ValueError("多帧 PDB/GRO 缺少可靠的时间轴，请先提供带物理时间的轨迹")
    for ts in u.trajectory[slice(start, stop, stride)]:
        if periodic:
            if (
                ts.dimensions is None
                or np.any(ts.dimensions[:3] <= 0)
                or not np.allclose(ts.dimensions[3:], 90)
            ):
                raise ValueError("此算法的周期模式要求正交盒")
            boxes.append(ts.dimensions[:3].copy() / 10.0)
        coords.append(ts.positions.copy() / 10.0)
        times.append(0.0 if static_format else ts.time)
        indices.append(ts.frame)
    if (
        not coords
        or not np.isfinite(coords).all()
        or not np.isfinite(times).all()
        or np.any(np.diff(times) <= 0)
    ):
        raise ValueError("轨迹为空、非有限或时间无序")
    return Frames(
        np.array(coords, dtype=float),
        np.array(times),
        np.array(boxes) if periodic else None,
        u,
        {
            "topology_sha256": sha(topology),
            "trajectory_sha256": sha(trajectory or topology),
            "time_source": "单帧结构相对零点" if static_format else "轨迹元数据",
            "frame_indices": indices,
            "time_ps": times,
            "stride": stride,
            "pbc": "orthorhombic minimum image" if periodic else "none",
        },
    )


def distances(a, b, box):
    return np.linalg.norm(mic(a[:, None] - b[None, :], box), axis=-1)


def rdf(frames, a, b, edges, homogeneous):
    edges = np.asarray(edges, float)
    if (
        homogeneous is not True
        or frames.boxes is None
        or edges[0] < 0
        or np.any(np.diff(edges) <= 0)
        or edges[-1] > np.min(frames.boxes) / 2
    ):
        raise ValueError("RDF 需要均相周期盒，且半径不超过最短边的一半")
    mask = np.asarray(a)[:, None] != np.asarray(b)
    if not mask.any():
        raise ValueError("没有独立粒子对")
    hist = np.zeros(len(edges) - 1)
    for xyz, box in zip(frames.coordinates, frames.boxes):
        d = distances(xyz[a], xyz[b], box)[mask]
        hist += np.histogram(d, edges)[0] * np.prod(box)
    return hist / (len(frames.times) * mask.sum() * 4 * np.pi / 3 * np.diff(edges**3))


def uniform(times):
    if len(times) < 2 or not np.allclose(
        np.diff(times), times[1] - times[0], rtol=2e-4, atol=1e-6
    ):
        raise ValueError("需要等间隔多帧时间序列")
    return times - times[0]


def msd(frames, ids, fit=None, axes=(0, 1, 2)):
    lag = uniform(frames.times)
    if not axes or len(set(axes)) != len(axes) or not set(axes) <= {0, 1, 2}:
        raise ValueError("维度无效")
    x = frames.coordinates[:, ids]
    if frames.boxes is not None:
        if not np.allclose(frames.boxes, frames.boxes[0]):
            raise ValueError("变胞展开需要专用方法")
        steps = mic(np.diff(x, axis=0), frames.boxes[0])
        x = np.concatenate([x[:1], x[:1] + np.cumsum(steps, axis=0)])
    x = x[:, :, axes]
    values = np.array(
        [0.0]
        + [np.mean(np.sum((x[k:] - x[:-k]) ** 2, axis=-1)) for k in range(1, len(x))]
    )
    result = {"lag_ps": lag.tolist(), "msd_nm2": values.tolist(), "axes": axes}
    if fit is not None:
        keep = (lag >= fit[0]) & (lag <= fit[1]) & (lag > 0)
        if sum(keep) < 3:
            raise ValueError("拟合至少需要三个正延迟")
        slope, intercept = np.polyfit(lag[keep], values[keep], 1)
        residual = values[keep] - (slope * lag[keep] + intercept)
        variance = np.sum((values[keep] - np.mean(values[keep])) ** 2)
        result["fit_r_squared"] = (
            float(1 - residual @ residual / variance) if variance > 0 else None
        )
        result.update(
            fit_ps=fit,
            D_nm2_ps=slope / (2 * len(axes)),
            intercept_nm2=intercept,
            assumption="选定窗口的 MSD 近似线性；相邻帧位移每轴小于半盒长，未移除整体漂移",
        )
    return result


def orientation(points, reference, kind):
    required = {"plane_normal": 3, "axis": 2}.get(kind)
    if (
        points.shape[1] != required
        or np.shape(reference) != (3,)
        or not np.isfinite(reference).all()
    ):
        raise ValueError("方向所需原子数或参考向量无效")
    v = points[:, 1] - points[:, 0]
    if kind == "plane_normal":
        v = np.cross(v, points[:, 2] - points[:, 0])
    elif kind != "axis":
        raise ValueError("几何取向仅支持 axis 和 plane_normal")
    norm = np.linalg.norm(v, axis=1) * np.linalg.norm(reference)
    if np.any(norm < 1e-12):
        raise ValueError("方向未定义")
    cos2 = np.clip((v @ reference / norm) ** 2, 0, 1)
    return {"cos2": cos2.tolist(), "P2": ((3 * cos2 - 1) / 2).tolist()}


def acf(values):
    x = np.asarray(values, float)
    if len(x) < 3 or np.var(x) < 1e-18:
        raise ValueError("序列过短或无方差")
    x = x - x.mean()
    corr = np.correlate(x, x, "full")[len(x) - 1 :] / (x @ x)
    stop = next((i for i, c in enumerate(corr[1:], 1) if c <= 0), len(x))
    return {
        "acf": corr.tolist(),
        "effective_samples": float(len(x) / (1 + 2 * sum(corr[1:stop]))),
    }


def whole(x, box, bonds=None):
    """Rebuild one connected molecule along bonds, checking cycle consistency."""
    if box is None or len(x) == 1:
        return x.copy()
    adj = [[] for _ in x]
    for i, j in bonds or []:
        adj[i].append(j)
        adj[j].append(i)
    result = np.empty_like(x)
    result[0] = x[0]
    seen, stack = {0}, [0]
    while stack:
        i = stack.pop()
        for j in adj[i]:
            proposed = result[i] + mic(x[j] - x[i], box)
            if j in seen:
                if not np.allclose(proposed, result[j], atol=1e-5):
                    raise ValueError("周期成环结构无法唯一重建")
            else:
                result[j] = proposed
                seen.add(j)
                stack.append(j)
    if len(seen) != len(x):
        raise ValueError("分子重建需要连通的键表")
    return result


def aligned(x, ref):
    x, ref = x - x.mean(0), ref - ref.mean(0)
    u, _, v = np.linalg.svd(x.T @ ref)
    u[:, -1] *= np.linalg.det(u @ v)
    return x @ u @ v


def dihedral(p):
    from MDAnalysis.lib.distances import calc_dihedrals

    return np.rad2deg(calc_dihedrals(*p.swapaxes(0, 1)))


def analyze(f, spec):
    """JSON method input. Atom indices in geometry selections follow topology order."""
    k = spec["analysis"]
    if k in ("contacts", "clusters") and (
        not np.isfinite(spec["cutoff_nm"]) or spec["cutoff_nm"] <= 0
    ):
        raise ValueError("需要正的有限截断")
    ids = f.ids(spec["selection"])
    x = f.coordinates[:, ids]
    boxes = f.boxes if f.boxes is not None else [None] * len(x)
    if k == "rdf":
        value = rdf(
            f, ids, f.ids(spec["other"]), spec["edges_nm"], spec["homogeneous"]
        ).tolist()
    elif k == "msd":
        value = msd(f, ids, spec.get("fit_ps"), tuple(spec.get("axes", [0, 1, 2])))
    elif k in ("distances", "contacts", "clusters"):
        b = f.ids(spec.get("other", spec["selection"]))
        if k == "clusters" and not np.array_equal(ids, b):
            raise ValueError("团簇需要相同节点集")
        value = []
        for p, box in zip(f.coordinates, boxes):
            d = distances(p[ids], p[b], box)
            if k == "clusters":
                value.append(
                    connected_components(d < spec["cutoff_nm"], directed=False)[
                        1
                    ].tolist()
                )
            else:
                valid = ids[:, None] != b
                value.append(
                    d[valid].tolist()
                    if k == "distances"
                    else int(np.sum((d < spec["cutoff_nm"]) & valid))
                )
    elif k in ("density", "spatial", "profile"):
        if f.boxes is None:
            raise ValueError("密度需要盒体积")
        masses = f.universe.atoms[ids].masses
        if not np.isfinite(masses).all() or min(masses) <= 0:
            raise ValueError("缺少质量")
        value = []
        for coords, box in zip(x, boxes):
            if k == "density":
                value.append(masses.sum() / 602.214076 / np.prod(box))
            else:
                frac = coords / box % 1
                if k == "profile":
                    grid = np.histogram(
                        frac[:, spec.get("axis", 2)],
                        spec["bins"],
                        range=(0, 1),
                        weights=masses,
                    )[0]
                else:
                    grid = np.histogramdd(
                        frac, bins=spec["bins"], range=[(0, 1)] * 3, weights=masses
                    )[0]
                value.append((grid * grid.size / 602.214076 / np.prod(box)).tolist())
    elif k in ("rmsd", "rmsf", "orientation", "dihedral", "com", "acf"):
        x = np.array([whole(p, b, spec.get("bonds")) for p, b in zip(x, boxes)])
        if k in ("rmsd", "rmsf"):
            ref = x[0] - x[0].mean(0)
            a = np.array([aligned(p, ref) for p in x])
            value = (
                np.mean(np.sum((a - ref) ** 2, axis=2), axis=1) ** 0.5
                if k == "rmsd"
                else np.mean(np.sum((a - a.mean(0)) ** 2, axis=2), axis=0) ** 0.5
            ).tolist()
        elif k == "orientation":
            value = orientation(x, spec["reference"], spec["kind"])
        elif k == "dihedral":
            if x.shape[1] != 4:
                raise ValueError("二面角需要四个有序原子")
            value = dihedral(x).tolist()
        else:
            center = np.average(x, axis=1, weights=f.universe.atoms[ids].masses)
            if f.boxes is not None:
                center %= f.boxes
            if k == "acf":
                uniform(f.times)
                value = acf(center[:, spec.get("axis", 2)])
            else:
                value = center.tolist()
    else:
        raise ValueError("未知分析")
    return {
        "algorithm_version": VERSION,
        "method": spec,
        "selected_indices": ids.tolist(),
        "other_indices": f.ids(spec["other"]).tolist() if "other" in spec else None,
        "provenance": f.provenance,
        "definition": DEFINITIONS[k],
        "values": value,
        "limits": "有限样本，误差需独立重复或分块估计；每个节点代表选择的一颗原子。",
    }


DEFINITIONS = {
    "rdf": "每帧有序异原子对壳层计数 × V / (候选对数 × 壳体积)，再做帧平均；无量纲，均相。",
    "msd": "所有时间原点与原子平均 |r(t+τ)-r(t)|²，nm²，恒胞最小镜像逐帧展开，相邻位移须小于半盒。",
    "distances": "有序非自身原子对的最小镜像欧氏距离，nm。各分子选择一个位点可用于分子间统计。",
    "contacts": "距离小于截断的有序非自身原子对数，相同选择双计。",
    "clusters": "截断邻接图连通分量标签，每帧独立。",
    "density": "选区总质量 / 全盒体积，g/cm³。",
    "profile": "各等分相对坐标薄层内质量 / 层体积，g/cm³。",
    "spatial": "相对盒坐标等体积网格内质量 / 格体积，g/cm³。",
    "rmsd": "无权刚体拟合首帧后 sqrt(mean_i |ri-ri0|²))，nm。",
    "rmsf": "对齐首帧后各原子相对时间平均位置的均方根波动，nm。",
    "orientation": "轴或平面法向与给定参考方向夹角 θ；cos²θ 与 (3cos²θ-1)/2，无量纲。",
    "dihedral": "沿指定四原子的有符号扭转角，度。",
    "com": "Σmiri/Σmi，整分子重建后质心折回盒内，nm。",
    "acf": "折回盒内的质心单轴坐标去均值；C(k)=Σx(t)x(t+k)/Σx²，ESS=N/(1+2ΣC)，首个非正项截断。",
}
