"""Sharp calibration uncertainty of window-integrated flux from spectral standards."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import csv
import hashlib
import json

import numpy as np
from scipy.linalg import qr
from scipy.optimize import linprog
from theory_lab.spectral_channel_bounds import read_traces
from theory_lab.spectral_width_ranking import OUT as WIDTH
from theory_lab.spectral_width_ranking import PRIOR, sheet

RUN = WIDTH.parent / "flux-calibration"


def band_shapes():
    raw = PRIOR / "ir-spectroscopy.xlsx"
    assert (
        hashlib.sha256(raw.read_bytes()).hexdigest()
        == "f69ffcfe7ea2a07eab6a44767eab1481706a9589801f514935fa6be816edd617"
    )
    with (WIDTH / "ir-widths.tsv").open() as rows:
        selected = {
            (int(r["cn"]), int(r["nn"])): r["split"]
            for r in csv.DictReader(rows, delimiter="\t")
            if r["integral"] and float(r["integral"]) > 100000
        }
    shapes, split, ids = [], [], []
    for row, cells in sheet(raw, 1):
        if row == 2:
            columns = list(cells)
            wavelengths = np.array([cells[c] for c in columns])
        if row < 3:
            continue
        key = (int(cells["B"]), int(cells["C"]))
        if key not in selected:
            continue
        counts = np.maximum([cells[c] for c in columns], 0)
        shapes.append(counts.reshape(20, 40).sum(1))
        split.append(selected[key])
        ids.append(key)
    assert (
        np.array_equal(wavelengths, np.arange(400, 800, 0.5))
        and split.count("held") == 233
    )
    return normalize(shapes), np.array(split), ids


def normalize(x):
    a = np.asarray(x, dtype=float)
    return a / a.sum(axis=-1, keepdims=True)


def select(dev):
    center = np.argmin(np.abs(dev - dev.mean(0)).sum(1))
    neighbors = np.argsort(np.abs(dev - dev[center]).sum(1), kind="stable")
    wave = np.argsort(dev @ np.arange(dev.shape[1]), kind="stable")
    pivots = qr(dev.T, pivoting=True, mode="economic")[2]
    return {"near": neighbors, "span": pivots, "color": wave}


def standards(dev, order, method, n):
    if method == "color":
        order = order[
            np.round(
                np.linspace(0, len(order) - 1, n) if n > 1 else [(len(order) - 1) / 2]
            ).astype(int)
        ]
    return dev[order[:n]]


def radius(q, S, eps, delta=0.2, step=None):
    rows = [S, -S]
    rhs = [np.full(len(S), eps)] * 2
    if step is not None:
        diff = np.diff(np.eye(len(q)), axis=0)
        rows.extend([diff, -diff])
        rhs.extend([np.full(len(diff), step)] * 2)
    fit = linprog(
        -q,
        A_ub=np.vstack(rows),
        b_ub=np.concatenate(rhs),
        bounds=(-delta, delta),
        method="highs",
    )
    if not fit.success:
        raise RuntimeError(fit.message)
    return max(0.0, -fit.fun), fit.x


def dual(q, S, eps, delta=0.2):
    # Signed coefficients split into their nonnegative parts; z bounds |residual|.
    n, m = S.shape
    A = np.column_stack([S.T, -S.T, -np.eye(m)])
    B = np.column_stack([-S.T, S.T, -np.eye(m)])
    fit = linprog(
        np.r_[np.full(2 * n, eps), np.full(m, delta)],
        A_ub=np.vstack([A, B]),
        b_ub=np.r_[q, -q],
        bounds=(0, None),
        method="highs",
    )
    if not fit.success:
        raise RuntimeError(fit.message)
    return fit.fun, fit.x[:n] - fit.x[n : 2 * n]


def device_window():
    edges = np.arange(420, 581, 20)
    out = {}
    for name, (x, y) in read_traces().items():
        assert x[0] <= 420 and x[-1] >= 580
        areas = []
        for a, b in zip(edges[:-1], edges[1:]):
            z = np.r_[a, x[(x > a) & (x < b)], b]
            areas.append(np.trapezoid(np.maximum(0, np.interp(z, x, y)), z))
        out[name] = normalize(areas)
    return out


def main():
    x, split, ids = band_shapes()
    dev = x[split == "dev"]
    held = x[split == "held"]
    np.savez_compressed(RUN / "shapes.npz", x=x, split=split, ids=ids)
    data = []
    for domain, train, test in [
        ("ir", dev, held),
        ("external", normalize(dev[:, 1:9]), np.array(list(device_window().values()))),
    ]:
        orders = select(train)
        for method, order in orders.items():
            for n in (1, 2, 4, 8):
                S = standards(train, order, method, n)
                for eps in (0, 0.005, 0.02):
                    v = [radius(q, S, eps)[0] for q in test]
                    data.append(
                        dict(
                            domain=domain,
                            method=method,
                            n=n,
                            eps=eps,
                            median=np.median(v),
                            p90=np.quantile(v, 0.9),
                            worst=max(v),
                            values=v,
                        )
                    )
    rng = np.random.default_rng(58115)
    err = 0
    for _ in range(100):
        S = normalize(rng.uniform(size=(4, 8)))
        q = rng.normal(size=8)
        E, v = radius(q, S, 0.005)
        D, c = dual(q, S, 0.005)
        assert np.max(abs(S @ v)) <= 0.0050001
        err = max(
            err,
            abs(E - D),
            abs(D - 0.2 * np.abs(q - S.T @ c).sum() - 0.005 * np.abs(c).sum()),
        )
    assert err < 1e-7
    (RUN / "results.json").write_text(
        json.dumps(
            dict(tables=data, external_names=list(device_window()), dual_error=err),
            allow_nan=False,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
