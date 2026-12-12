import json
import math
import uuid
import numpy as np
from ase import Atoms
from scipy.stats import t
from .workflow import save


def read(path):
    return json.loads(path.read_text())


def compare(batch, prop, steps):
    """Match same input frame and identical coordinates. Excited states are energy ranks."""
    if len(set(steps)) != len(steps) or len(steps) < 2:
        raise ValueError("choose at least two distinct steps")
    groups = {}
    for r in read(batch / "manifest.json"):
        if r.get("step") in steps:
            if r["status"] != "success":
                raise ValueError(r)
            folder = batch / r["result"]
            task = read(folder / "input.json")
            val = read(folder / "report.json")["properties"][prop]
            geom = task["geometry"]
            if task["kind"] in ("xtb_opt", "ground_opt"):
                geom = read(folder / "raw.json")["geometry"]
            groups.setdefault((r["input"], r["frame"]), {})[r["step"]] = (
                val,
                geom,
                r["result"],
            )
    out = []
    for key, items in groups.items():
        base, geom, _ = items[steps[0]]
        for step in steps[1:]:
            v, g, path = items[step]
            if g != geom or v["unit"] != base["unit"]:
                raise ValueError("geometry or unit mismatch")
            out.append(
                dict(
                    input=key[0],
                    frame=key[1],
                    steps=[steps[0], step],
                    second_minus_first=v["value"] - base["value"],
                    unit=v["unit"],
                    sources=[items[steps[0]][2], path],
                    state_identity="uncertain across methods",
                )
            )
    if not out:
        raise ValueError("no comparable results")
    return out


def analyze(batch, step, prop, independent):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    cfg = read(batch / "config.json")
    records = []
    reference = None
    previous = []
    for row in read(batch / "manifest.json"):
        if row.get("step") != step:
            continue
        if row["status"] != "success":
            raise ValueError(f"incomplete ensemble: {row}")
        folder = batch / row["result"]
        task = read(folder / "input.json")
        # Optimizations are compared at their final coordinates.
        g = (
            read(folder / "raw.json")["geometry"]
            if task["kind"] in ("xtb_opt", "ground_opt")
            else task["geometry"]
        )
        item = cfg["inputs"][row["input"]]
        # Across files, ensemble author asserts identical molecule and atom mapping.
        val = read(folder / "report.json")["properties"][prop]
        ids = item.get("dihedral")
        from rdkit import Chem
        from rdkit.Chem import rdDetermineBonds

        block = (
            str(len(g["symbols"]))
            + "\n\n"
            + "".join(
                f"{s} {x} {y} {z}\n"
                for s, (x, y, z) in zip(g["symbols"], g["angstrom"])
            )
        )
        graph = Chem.MolFromXYZBlock(block)
        rdDetermineBonds.DetermineConnectivity(graph)
        edges = sorted(
            tuple(sorted((bond.GetBeginAtomIdx(), bond.GetEndAtomIdx())))
            for bond in graph.GetBonds()
        )
        signature = (
            item.get("ensemble", row["input"]),
            g["symbols"],
            edges,
            g["charge"],
            g["multiplicity"],
            task["profile"],
            ids,
            val["unit"],
        )
        if reference is not None and signature != reference:
            raise ValueError(
                "mixed ensemble, atom mapping, electronic state, method, torsion or unit"
            )
        reference = signature
        if not isinstance(val["value"], (float, int)):
            raise ValueError("choose a scalar observable")
        atoms = Atoms(g["symbols"], positions=g["angstrom"])
        coords = atoms.positions - atoms.positions.mean(axis=0)
        matches = []
        for idx, other in enumerate(previous):
            u, _, vh = np.linalg.svd(coords.T @ other)
            u[:, -1] *= np.linalg.det(u @ vh)
            rmsd = np.sqrt(np.mean(np.sum((coords @ u @ vh - other) ** 2, axis=1)))
            if rmsd < 0.1:
                matches.append(idx + 1)
        previous.append(coords)
        angle = None
        if ids:
            if len(set(ids)) != 4 or min(ids) < 1 or max(ids) > len(atoms):
                raise ValueError("dihedral requires four distinct 1-based atom indices")
            angle = atoms.get_dihedral(*(i - 1 for i in ids))
        records.append(
            dict(
                input=row["input"],
                frame=row["frame"],
                value=val["value"],
                angle_deg=angle,
                rmsd_below_0_1_angstrom=matches,
                source="../" + row["result"] + "/report.json",
                pointer="/properties/" + prop,
            )
        )
    if not records:
        raise ValueError("empty selection")
    x = np.array([r["value"] for r in records])
    hist, edges = np.histogram(x, bins="auto")
    stats = dict(
        n=len(x),
        mean=x.mean(),
        median=np.median(x),
        sample_sd=x.std(ddof=1) if len(x) > 1 else None,
        quantiles_05_25_75_95=np.quantile(x, [0.05, 0.25, 0.75, 0.95]).tolist(),
        unit=reference[-1],
        counts=hist.tolist(),
        bin_edges=edges.tolist(),
        weighting="equal weight per input frame",
    )
    if independent and len(x) > 1:
        d = t.ppf(0.975, len(x) - 1) * stats["sample_sd"] / math.sqrt(len(x))
        stats["mean_95pct_t_interval"] = [x.mean() - d, x.mean() + d]
        stats["assumption"] = (
            "User asserts iid population draws; approximate Student interval for the mean."
        )
    directory = batch / ("analysis-" + uuid.uuid4().hex)
    directory.mkdir()
    fig, ax = plt.subplots()
    if records[0]["angle_deg"] is not None:
        angles = np.array([r["angle_deg"] for r in records])
        ax.scatter(angles, x)
        ax.set(xlabel="Dihedral (degrees)", ylabel=f"{prop} ({reference[-1]})")
        cos = np.cos(np.deg2rad(angles))
        if len(x) >= 3 and np.ptp(cos) > 1e-10 and np.ptp(x) > 1e-12:
            stats["pearson_vs_cos_dihedral"] = np.corrcoef(cos, x)[0, 1]
    else:
        ax.hist(x, bins=edges)
        ax.set(xlabel=f"{prop} ({reference[-1]})", ylabel="Frame count")
    fig.tight_layout()
    fig.savefig(directory / "distribution.png")
    plt.close(fig)
    save(
        directory / "summary.json",
        dict(step=step, property=prop, statistics=stats, frames=records),
    )
    return directory
