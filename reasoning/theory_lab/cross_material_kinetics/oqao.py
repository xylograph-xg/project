"""Reconstruct Supplementary Fig. S2(a) and compare its fixed delayed window."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json
from theory_lab.cross_material_kinetics.paths import RUN
import numpy as np
import pymupdf
from theory_lab.cross_material_kinetics.window import project, modes, first_metrics, bin_signal, lifetime

here = RUN
pdf = here.parent.parent / "triplet-identifiability/OQAO-SI.pdf"
names = ["toluene", "chloroform", "chlorobenzene", "o-dichlorobenzene"]
# S1: tau_ISC and tau_r in ns. S2: RISC, E->L, L->E, loss E, loss L in us.
rows = [
    [18.5, 13.3, 156, 55, 240, 52, 210],
    [28.9, 13.8, 53, 5.2, 51, 58, 140],
    [30.3, 11.6, 78, 1.70, 10.6, 22, 76],
    [19.5, 12.5, 20, 0.59, 5.2, 12, 180],
]
bounds = np.arange(10, 101, 5.0)
centres = (bounds[1:] + bounds[:-1]) / 2


def vector_trace(drawing, x0, xs, y0, ys, step, phase):
    # The PDF strokes are path-simplified, sometimes backtracking in x.
    # Collect both endpoints on their native grid; interpolate log height inside subpaths.
    # A jump across subpaths marks a clipped log(0) and must never be bridged.
    grid = np.arange(int(-18 / step), int(600 / step) + 1) * step + phase
    y = np.zeros_like(grid)
    paths = []
    for _, a, b in drawing["items"]:
        if not paths or abs(a - paths[-1][-1]) > 0.001:
            paths.append([a])
        paths[-1].append(b)
    for path in paths:
        coords = np.array(path)
        t = (coords[:, 0] - x0) / xs
        signal = 10 ** ((y0 - coords[:, 1]) / ys)
        signal[coords[:, 1] >= drawing["rect"].y1 - 0.01] = 0
        ix = np.round((t - phase) / step).astype(int)
        indices = np.unique(ix)
        heights = np.array([signal[ix == j].max() for j in indices])
        select = (grid >= indices[0] * step + phase - 0.001) & (
            grid <= indices[-1] * step + phase + 0.001
        )
        level = np.interp(
            grid[select], indices * step + phase, np.log(np.maximum(heights, 1e-12))
        )
        y[select] = np.maximum(y[select], np.exp(level))
    return grid, y


def extract():
    d = pymupdf.open(pdf)[5].get_drawings()
    x0 = d[3]["rect"].x0
    sx = (d[9]["rect"].x0 - x0) / 600
    y0 = d[15]["rect"].y0
    sy = y0 - d[16]["rect"].y0
    out = []
    for idx, step in zip(range(66, 71), [1 / 12, *[1 / 6] * 4]):
        p = d[idx]
        coords = np.array([a for item in p["items"] for a in item[1:]])
        t_peak = (coords[np.argmin(coords[:, 1]), 0] - x0) / sx
        phase = t_peak % step
        out.append(vector_trace(p, x0, sx, y0, sy, step, phase))
    return out


def fit_oqao(name, row, measurement, irf):
    t, y = measurement
    # Per-condition scales differ. Read the digitized noise within the same time trace.
    observed = np.array(
        [np.mean(y[(t >= a) & (t < b)]) for a, b in zip(bounds, bounds[1:])]
    )
    krisc, u, v, le, ll = 1 / np.array(row[2:])
    isc, rad = 1000 / np.array(row[:2])
    K = np.array([[isc + rad, -krisc, 0], [-isc, krisc + u + le, -v], [0, -u, v + ll]])
    op = np.array([rad, 0, 0])
    p = np.array([1.0, 0, 0])
    f = K[1:, 1:]
    q = np.array([1.0, 0])
    r = np.array([krisc, 0])
    fres = first_metrics(f, q, r)
    fs = first_metrics(*project(f, 0, q, r))
    assert abs(fs["success"] - fres["success"]) < 1e-12
    reduced, prepared, observed_from, _ = project(K, 1, p, op)
    assert np.isclose(
        op @ np.linalg.solve(K, p), observed_from @ np.linalg.solve(reduced, prepared)
    )
    rng = np.random.default_rng(31002)
    # Resample adjacent groups of three points within each bin, conditional on that trace.
    multipliers = []
    for a, b in zip(bounds, bounds[1:]):
        take = (t >= a) & (t < b)
        chunks = np.array_split(y[take], 10)
        means = np.array([np.mean(c) for c in chunks])
        multipliers.append(rng.choice(means, (2000, 10)).mean(axis=1) / means.mean())
    factors = np.array(multipliers).T
    # A zero-count time bin has no logarithmic lifetime. Record rejection explicitly.
    valid = np.all(factors > 1e-8, axis=1)
    factors = factors[valid]
    ti, yi = irf
    bg = yi[(ti >= 10) & (ti < 100)].mean()
    kcore = (ti >= -0.3) & (ti <= 2.4)
    kwide = (ti >= -0.3) & (ti < 100)
    out = {}
    for key, km in [("core", kcore), ("including_late_counts", kwide)]:
        delays = ti[km] - ti[yi.argmax()]
        mass = np.maximum(0, yi[km] - bg)
        mass /= mass.sum()
        # Positions past the last bound still allow earlier periodic pulses.
        for label, (A, init, read) in [
            ("full", (K, p, op)),
            ("schur", (reduced, prepared, observed_from)),
        ]:
            pole, amp = modes(A, init, read)
            sig = bin_signal(pole, amp, bounds, delays, mass, 1e6 / 1326)
            fits = -1 / (
                np.log(sig * factors)
                @ (centres - centres.mean())
                / np.sum((centres - centres.mean()) ** 2)
            )
            out[key + "_" + label] = dict(
                fit_us=float(lifetime(sig, centres)),
                conditional_noise_90_us=np.percentile(fits, [5, 95]).tolist(),
                pl_slow_amplitude_per_us=float(amp[0]),
                pl_slow_rate_per_us=float(pole[0]),
                bin_flux_per_us=sig.tolist(),
                poles_per_us=pole.tolist(),
                optical_amplitudes_per_us=amp.tolist(),
                window_photons=float(sig @ np.diff(bounds)),
            )
    obs_fits = -1 / (
        np.log(observed * factors)
        @ (centres - centres.mean())
        / np.sum((centres - centres.mean()) ** 2)
    )
    dmin = v / (v + ll)
    dmax = (u + le) / u
    return dict(
        sample=name,
        bootstrap_valid=int(valid.sum()),
        exchange_mass_E=v / (u + v),
        mass_interval=[v / (v + dmax**2 * u), v / (v + dmin**2 * u)],
        first_full=fres,
        first_schur=fs,
        measured_bins=observed.tolist(),
        measured_fit_us=float(lifetime(observed, centres)),
        measured_fit_conditional_90_us=np.percentile(obs_fits, [5, 95]).tolist(),
        optical=out,
    )


def run():
    irf, *meas = extract()
    result = [fit_oqao(n, r, m, irf) for n, r, m in zip(names, rows, meas)]
    ds = pymupdf.open(pdf)[5].get_drawings()
    for res, (stroke, t0, zero, one) in zip(
        result,
        [
            (228, 163, 175, 176),
            (294, 237, 247, 248),
            (363, 303, 315, 316),
            (431, 372, 384, 385),
        ],
    ):
        x0 = ds[t0]["rect"].x0
        xs = (ds[t0 + 1]["rect"].x0 - x0) / 50
        y0 = ds[zero]["rect"].y0
        ys = y0 - ds[one]["rect"].y0
        path = ds[stroke]
        coords = np.array([a for item in path["items"] for a in item[1:]])
        phase = ((coords[np.argmin(coords[:, 1]), 0] - x0) / xs) % (1 / 6)
        t, y = vector_trace(path, x0, xs, y0, ys, 1 / 6, phase)
        bins = [y[(t >= a) & (t < b)].mean() for a, b in zip(bounds, bounds[1:])]
        res["independent_redrawing_us"] = float(lifetime(bins, centres))
    (here / "oqao.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    run()
