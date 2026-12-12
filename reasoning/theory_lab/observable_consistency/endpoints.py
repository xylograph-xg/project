"""Two externally calibrated positive spectral endpoints and a log-odds slope."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import itertools
import json

import numpy as np
from theory_lab.observable_consistency.gates import DATA, OUT
from scipy.optimize import brentq, minimize_scalar


def slope_interval(times, lo, hi, left, right):
    """Intersect all pairwise intercept bounds at a fixed pair of pure ratios."""
    lo, hi = np.asarray(lo), np.asarray(hi)
    if np.any(lo > hi) or np.any(hi <= left) or np.any(lo >= right):
        return None
    lower = np.full(len(times), -np.inf)
    upper = np.full(len(times), np.inf)
    use = lo > left
    lower[use] = np.log((lo[use] - left) / (right - lo[use]))
    use = hi < right
    upper[use] = np.log((hi[use] - left) / (right - hi[use]))
    a, b = -np.inf, np.inf
    for i, j in itertools.combinations(range(len(times)), 2):
        dt = times[j] - times[i]
        a = max(a, (lower[j] - upper[i]) / dt)
        b = min(b, (upper[j] - lower[i]) / dt)
    return None if a > b else (a, b)


def symmetric(p, reading, endpoint):
    log_odds = np.log((1 - p) / p)
    low = np.log((1 - p - reading + endpoint) / (p + reading + endpoint)) / log_odds
    high = np.log((1 - p + reading - endpoint) / (p - reading - endpoint)) / log_odds
    return low, high


def design(reading, endpoint):
    def loss(p):
        l, h = symmetric(p, reading, endpoint)
        return max(1 - l, h - 1)

    fit = minimize_scalar(
        loss,
        bounds=(endpoint + reading + 1e-7, 0.5 - reading - 1e-7),
        method="bounded",
        options={"xatol": 1e-13},
    )
    p = fit.x
    limits = symmetric(p, reading, endpoint)
    # Exhaust the vertices of the two shared endpoint and two readout errors.
    traces = []
    for i, j, k, l in itertools.product([-1, 1], repeat=4):
        y, z = p + reading * k, 1 - p + reading * l
        lo, hi = i * endpoint, 1 + j * endpoint
        slope = np.log((z - lo) * (hi - y) / ((hi - z) * (y - lo)))
        traces.append(slope / (2 * np.log((1 - p) / p)))
    assert np.allclose(limits, [min(traces), max(traces)])
    return {
        "reading": reading,
        "endpoint": endpoint,
        "low_fraction": p,
        "relative_slope": limits,
    }


def main():
    seven = json.loads((DATA / "material-results.json").read_text())["4CzIPN"]
    t, lo, hi = [np.array(seven[k]) for k in ["times", "lower", "upper"]]
    rates = slope_interval(t, lo, hi, 0.843, 0.921)
    assert rates and np.isinf(rates[1])
    # Table 4, Patterson, J. Chem. Educ. 76, 395 (1999); sign convention reversed here.
    ph = np.array([3.35, 3.65, 3.94, 4.30, 4.64])
    absorbance = np.array([0.170, 0.287, 0.411, 0.562, 0.670])
    acid, base = 0.006, 0.818
    logit = np.log10((absorbance - acid) / (base - absorbance))
    slope, intercept = np.polyfit(ph, logit, 1)
    pka = -intercept / slope
    assert round(slope, 2) == 0.96 and round(pka, 2) == 3.95

    def consistent(radius, target=None):
        pair = slope_interval(ph, absorbance - radius, absorbance + radius, acid, base)
        return pair is not None and (target is None or pair[0] <= target <= pair[1])

    def first(target):
        low, high = 0.0, 0.035
        assert consistent(high, target)
        for _ in range(50):
            mid = (low + high) / 2
            if consistent(mid, target):
                high = mid
            else:
                low = mid
        return high

    pair = slope_interval(ph, absorbance - 0.01, absorbance + 0.01, acid, base)
    real = {
        "ols_slope_per_ph": slope,
        "ols_pKa": pka,
        "calibrated_endpoints": [acid, base],
        "plotted": [ph.tolist(), absorbance.tolist()],
        "min_abs_error": first(None),
        "min_abs_error_unit_slope": first(np.log(10.0)),
        "slope_at_001": (np.array(pair) / np.log(10.0)).tolist(),
    }
    p = brentq(lambda x: (1 - 2 * x) * np.log((1 - x) / x) - 1, 0.1, 0.4)
    result = {
        "seven_gate_fixed_endpoints": [0.843, 0.921],
        "seven_gate_lower": rates[0],
        "seven_gate_upper": "unbounded",
        "ideal_symmetric_fraction": p,
        "scenarios": [design(0.01, e) for e in [0.0, 0.01, 0.03, 0.08]],
        "indicator": real,
    }
    (OUT / "endpoints.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    main()
