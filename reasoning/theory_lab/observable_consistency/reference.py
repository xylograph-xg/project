"""Bound the transfer bias produced by different within-band spectra of source and standard."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import itertools
import json

import numpy as np
from scipy.optimize import brentq
from theory_lab.observable_consistency.spectra import OUT, RESEARCH, read_traces
from theory_lab.spectral_channel_design import nonnegative_envelope

BANDS = [(463.0, 471.0), (471.0, 479.0), (491.0, 517.0)]


def knots(trace, a, b):
    x, y = trace
    nodes = np.r_[a, x[(x > a) & (x < b)], b]
    return nodes, np.interp(nodes, x, y)


def positive_integral(nodes, y):
    # Include sign crossings of the piecewise-linear difference before integrating.
    x, positive = nonnegative_envelope((nodes, y), 0.0)
    return np.trapezoid(positive, x)


def weight_error(trace, a, b, shift=1.0, reading=0.005):
    x, y = knots(trace, a, b)
    _, extended = knots(trace, a - shift, b + shift)
    return min(
        1.0,
        (shift * sum(abs(np.diff(extended))) + reading * (b - a)) / np.trapezoid(y, x),
    )


def weights(target, probe, a, b):
    x, y = knots(target, a, b)
    tx, p = knots(probe, a, b)
    grid = np.unique(np.r_[x, tx])
    s = np.interp(grid, x, y) / np.trapezoid(y, x)
    p = np.interp(grid, tx, p) / np.trapezoid(p, tx)
    return grid, s, p


def maximum(nodes, s, p, k):
    if k <= 1.0 or np.max(abs(s - p)) < 1e-14:
        return 1.0

    def equation(value):
        return 1 - value + (k - 1) * positive_integral(nodes, s - value * p)

    gamma = brentq(equation, 1.0, k, xtol=1e-13)
    # Independently realize the optimizing binary transfer on the continuous interval.
    diff = s - gamma * p
    cross = np.flatnonzero(diff[:-1] * diff[1:] < 0)
    roots = nodes[cross] - np.diff(nodes)[cross] * diff[cross] / np.diff(diff)[cross]
    z = np.sort(np.r_[nodes, roots])
    active = np.interp((z[:-1] + z[1:]) / 2, nodes, diff) > 0
    transfer = np.where(active, k, 1.0)

    def integral(values):
        vals = np.interp(z, nodes, values)
        return sum(np.diff(z) * (vals[:-1] + vals[1:]) * transfer / 2)

    assert abs(gamma - integral(s) / integral(p)) < 1e-9
    return gamma


def profile(target, probe, probe_error):
    density = [weights(target, probe, a, b) for a, b in BANDS]
    tv = [positive_integral(x, s - p) for x, s, p in density]
    bound = [
        min(
            1.0,
            d
            + weight_error(target, a, b)
            + (weight_error(probe, a, b) if probe_error else 0.0),
        )
        for d, (a, b) in zip(tv, BANDS)
    ]

    def log_range(slope, mode):
        upper = []
        inverse = []
        for i, ((a, b), (x, s, p)) in enumerate(zip(BANDS, density)):
            k = np.exp(slope * (b - a))
            if mode == "nominal_extremes":
                u, v = maximum(x, s, p, k), maximum(x, p, s, k)
            else:
                mismatch = bound[i] if mode == "bounded_digitization" else 1.0
                u = v = 1 + (k - 1) * mismatch
            upper.append(u)
            inverse.append(v)
        return max(
            np.log(upper[i] * inverse[j])
            for i, j in itertools.permutations(range(len(BANDS)), 2)
        )

    noon = json.loads(
        (RESEARCH / "projective-gate-kinetics/noon/calibration.json").read_text()
    )
    limit = next(r["bracket"][0] for r in noon["nominal467"] if r["bands"] == [3, 4, 6])
    rows = []
    for c in (1.0, 1.05, 1.20):
        entry = {
            "upper_reference_spread": c,
            "universal_within_band_factor": np.sqrt(limit / c),
        }
        for mode in ("nominal_extremes", "bounded_digitization", "arbitrary_spectra"):
            cap = lambda slope, mode=mode, c=c: (
                log_range(slope, mode) - np.log(limit / c)
            )
            if cap(0.3) > 0:
                entry[mode] = brentq(cap, 0.0, 0.3, xtol=1e-12)
            else:
                entry[mode] = None
        rows.append(entry)
    return {
        "threshold": limit,
        "central_band_tv": tv,
        "upper_band_tv": bound,
        "slope_limits_per_nm": rows,
    }


if __name__ == "__main__":
    traces = read_traces()
    target = nonnegative_envelope(traces["Mes_D2"], 0.0)
    flat = (np.array([450.0, 530.0]), np.ones(2))
    film = nonnegative_envelope(traces["Mes_P"], 0.0)
    result = {
        "windows_nm": BANDS,
        "flat_detected_standard": profile(target, flat, False),
        "thin_film_shape_proxy": profile(target, film, True),
    }
    (OUT / "reference.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n"
    )
    for group in ("flat_detected_standard", "thin_film_shape_proxy"):
        print(group, result[group])
