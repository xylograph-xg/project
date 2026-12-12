"""Experimental geometric network for future site-energy / coupling calculations."""

import numpy as np

from .analysis import mic
from .quantum import molecule


def network(frames, sites, cutoff_nm):
    if cutoff_nm <= 0 or not sites:
        raise ValueError("需要节点与正截断距离")
    centers, used = [], set()
    for site in sites:
        ids = frames.ids(site["selection"])
        if used.intersection(ids):
            raise ValueError("分子节点重叠")
        used.update(ids)
        x = molecule(frames, ids, site.get("bonds"))
        centers.append(np.average(x, axis=1, weights=frames.universe.atoms[ids].masses))
    edges = []
    for t, coords in enumerate(np.swapaxes(centers, 0, 1)):
        box = None if frames.boxes is None else frames.boxes[t]
        row = []
        for a in range(len(sites)):
            for b in range(a):
                d = float(np.linalg.norm(mic(coords[a] - coords[b], box)))
                if d <= cutoff_nm:
                    row.append(
                        {
                            "nodes": [b, a],
                            "distance_nm": d,
                            "coupling_eV": None,
                            "rate_per_s": None,
                        }
                    )
        edges.append(row)
    return {
        "status": "EXPERIMENTAL_GEOMETRY",
        "sites": sites,
        "cutoff_nm": cutoff_nm,
        "edges": edges,
        "provenance": frames.provenance,
        "definition": "按整分子质心最小镜像距离连接，边上电子参数待独立计算",
    }
