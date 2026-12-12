"""Validate coarse spectral calibration on fine measured shapes and alternate standards."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import itertools
import json
import sqlite3
from datetime import datetime
from zoneinfo import ZoneInfo

import numpy as np
from theory_lab.flux_calibration import PRIOR, RUN, normalize, select
from scipy.optimize import linprog
from scipy.sparse import csr_matrix, diags, vstack
from theory_lab.spectral_width_ranking import sheet


def fine_data():
    data = np.load(RUN / "shapes.npz")
    keys = {tuple(key): i for i, key in enumerate(data["ids"])}
    x = np.empty((len(keys), 800))
    for row, cells in sheet(PRIOR / "ir-spectroscopy.xlsx", 1):
        if row == 2:
            names = list(cells)
        if row < 3:
            continue
        key = int(cells["B"]), int(cells["C"])
        if key in keys:
            x[keys[key]] = normalize(np.maximum([cells[n] for n in names], 0))
    assert np.allclose(x.reshape(len(x), 20, 40).sum(2), data["x"])
    return x, data["split"], data["ids"]


def solve(target, standards, knots, slope):
    steps = 0.5 * np.diff(knots)
    n = len(knots)
    diff = diags([-np.ones(n - 1), np.ones(n - 1)], [0, 1], shape=(n - 1, n))
    mat = vstack(
        [csr_matrix(standards), csr_matrix(-standards), diff, -diff], format="csr"
    )
    rhs = np.r_[np.full(2 * len(standards), 0.005), slope * steps, slope * steps]
    f = linprog(-target, A_ub=mat, b_ub=rhs, bounds=(-0.2, 0.2), method="highs")
    if not f.success:
        raise RuntimeError(f.message)
    k = len(standards)
    dual = f.ineqlin.marginals
    return -f.fun, dual[k : 2 * k] - dual[:k]


def coarse(q, S, knots, slope):
    grid = np.arange(len(q))
    left = np.clip(np.searchsorted(knots, grid, side="right") - 1, 0, len(knots) - 2)
    width = np.diff(knots)[left]
    t = (grid - knots[left]) / width

    def project(r):
        return np.bincount(
            left, weights=r * (1 - t), minlength=len(knots)
        ) + np.bincount(left + 1, weights=r * t, minlength=len(knots))

    e, c = solve(project(q), np.stack([project(s) for s in S]), knots, slope)
    b = np.minimum(0.4, slope * width * t * (1 - t))
    residual = abs(q - c @ S)
    terms = np.bincount(left, weights=b * residual)
    return e, e + sum(terms), np.argmax(terms), np.argmax(np.bincount(left, weights=q))


def evaluate(q, S, slope):
    fine, _ = solve(q, S, np.arange(q.size), slope)
    result = []
    for segments in (4, 8, 16):
        knots = np.round(np.linspace(0, q.size - 1, segments + 1)).astype(int)
        e, upper, worst, bright = coarse(q, S, knots, slope)
        assert e <= fine + 5e-7 and fine <= upper + 5e-7, (e, fine, upper)
        additions = []
        for index in (worst, bright, np.argmax(np.diff(knots))):
            midpoint = (knots[index] + knots[index + 1]) // 2
            l, u, _, _ = coarse(q, S, np.sort(np.r_[knots, midpoint]), slope)
            assert l <= fine + 5e-7 and fine <= u + 5e-7
            additions.append([l, u])
        result.append([segments, e, upper, additions])
    return dict(fine=fine, coarse=result)


def run():
    import time
    from argparse import ArgumentParser

    parser = ArgumentParser()
    parser.add_argument(
        "--until",
        required=True,
        help="Shanghai local timestamp, e.g. 2026-12-01T23:57:00",
    )
    args = parser.parse_args()
    end = (
        datetime.fromisoformat(args.until)
        .replace(tzinfo=ZoneInfo("Asia/Shanghai"))
        .timestamp()
    )
    x, split, ids = fine_data()
    dev = x[split == "dev"]
    held = x[split == "held"]
    d20 = dev.reshape(len(dev), 20, 40).sum(2)
    db = sqlite3.connect(RUN / "resolution.sqlite")
    db.execute(
        "create table if not exists trials(panel integer, k integer, slope real, target integer, result text, primary key(panel,k,slope,target))"
    )
    for panel in itertools.count():
        # Panel zero uses all development spectra. Further panels model restricted
        # availability of standards from randomly selected development ligand families.
        fam = ids[split == "dev", 1]
        if panel:
            rng = np.random.default_rng(98143 + panel)
            use = np.flatnonzero(
                np.isin(fam, rng.choice(np.unique(fam), size=4, replace=False))
            )
        else:
            use = np.arange(len(dev))
        order = use[select(d20[use])["span"][:8]]
        tasks = list(itertools.product((4, 8), (0.001, 0.005, 0.02), range(len(held))))
        np.random.default_rng(21005 + panel).shuffle(tasks)
        for k, slope, target in tasks:
            if time.time() >= end:
                return
            key = (panel, k, slope, target)
            if db.execute(
                "select 1 from trials where panel=? and k=? and slope=? and target=?",
                key,
            ).fetchone():
                continue
            r = evaluate(held[target], dev[order[:k]], slope)
            with db:
                db.execute(
                    "insert into trials values(?,?,?,?,?)",
                    (*key, json.dumps(r, separators=(",", ":"))),
                )


if __name__ == "__main__":
    run()
