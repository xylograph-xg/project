"""Bound a shared two-exponential band-ratio fit without truncating the gap in the proof."""

import hashlib
import itertools
import json
import zipfile
from research_paths import RESEARCH

import numpy as np
from scipy.optimize import brentq, minimize
from scipy.special import expit

DATA = RESEARCH / "projective-gate-kinetics"
OUT = RESEARCH / "observable-consistency"


def time_cross(gap, times):
    x, y, z = np.diff(times)
    if gap == 0:
        return (x + y) * (y + z) / (x * z)
    return (
        np.sinh((x + y) * gap / 2)
        * np.sinh((y + z) * gap / 2)
        / (np.sinh(x * gap / 2) * np.sinh(z * gap / 2))
    )


def cross(values):
    a, b, c, d = values
    return (c - a) * (d - b) / ((b - a) * (d - c))


def exact_example():
    times = np.arange(5, dtype=float)
    base = 1 / (1 + 4 * 2 ** (-times))
    observed = base + 0.001 * (-1) ** times
    checks = []
    for ids in itertools.combinations(range(5), 4):
        t, q = times[list(ids)], observed[list(ids)]
        cr = cross(q)
        gap = brentq(lambda g, t=t, cr=cr: time_cross(g, t) - cr, 0, 10, xtol=1e-14)
        z = np.exp(-gap * (t - t[0]))
        mat = np.column_stack([np.ones(4), z, -q * z])
        a, b, d = np.linalg.lstsq(mat, q, rcond=None)[0]
        assert min(1 + d * z) > 0 and max(abs((a + b * z) / (1 + d * z) - q)) < 1e-12
        checks.append(
            {
                "gates": ids,
                "gap": gap,
                "max_error": float(max(abs((a + b * z) / (1 + d * z) - q))),
            }
        )
    return {"ratios": observed.tolist(), "error": 0.001, "quartets": checks}


def read_epr(name, subset):
    old = json.loads((DATA / "material-results.json").read_text())[name]
    with zipfile.ZipFile(DATA / "sources/cambridge.zip") as archive:
        member = next(
            k
            for k in archive.namelist()
            if k.startswith("TADF") and "FigS1" in k and name in k
        )
        with archive.open(member) as f:
            m = np.loadtxt(f)
    fields, t = m[1:, 0], np.rint(m[0, 1:] * 1000).astype(int)
    times = np.arange(200, 1401, 100)
    all_gates = []
    errors = []
    for center, sign in zip(old["field_mT"], [1, -1]):
        ids = np.flatnonzero(abs(fields - center) <= 2)
        if subset != "all":
            ids = ids[subset::2]
        row = sign * m[1:, 1:][ids].mean(0)
        row -= row[(t >= -500) & (t < -80)].mean()
        means = np.lib.stride_tricks.sliding_window_view(row, 80).mean(-1)
        all_gates.append(means[times - 40 - t[0]])
        errors.append(max(abs(means[np.arange(-500, -100, 80) - t[0]])))
    if subset == "all":
        assert np.allclose(
            np.array(all_gates)[0, ::2] / np.array(all_gates)[1, ::2], old["ratios"]
        )
        assert np.allclose(errors, old["abs_baseline"])
    return times / 1000, *all_gates, *errors


def projective_ratio(times, left, right, log_end_weight, log_gap):
    """Use endpoint ratios and positive endpoint denominator weights. Formal gap scaled to time span."""
    u = (times - times[0]) / np.ptp(times)
    g = np.exp(log_gap)
    x = u[1:-1]
    log_odds = np.log(-np.expm1(-g * x)) - np.log(-np.expm1(-g * (1 - x))) + g * x
    mix = np.r_[0.0, expit(log_end_weight + log_odds), 1.0]
    return left + (right - left) * mix


def signed_residual(predicted, a, b, ea, eb):
    return (a - b * predicted) / (ea + eb * np.abs(predicted))


def error_interval(a, b, ea, eb, scale):
    assert np.all(b - scale * eb > 0)
    candidates = [
        (a + i * ea * scale) / (b + j * eb * scale)
        for i, j in itertools.product([-1, 1], repeat=2)
    ]
    return np.min(candidates, axis=0), np.max(candidates, axis=0)


def fit_candidate(times, a, b, ea, eb):
    ratios = a / b
    spread = max(np.ptp(ratios), 0.01)

    def residual(pars):
        return signed_residual(projective_ratio(times, *pars[:4]), a, b, ea, eb)

    best = None
    for gap, location in [
        (1, 0.5),
        (0.02, 0.5),
        (5, 0.25),
        (15, 0.25),
        (40, 0.25),
        (10, 0.7),
        (80, 0.8),
    ]:
        init = [ratios[0], ratios[-1], -gap * location, np.log(gap), 0.0]
        init[-1] = np.max(abs(residual(init))) + 0.01
        fit = minimize(
            lambda p: p[-1],
            init,
            method="SLSQP",
            bounds=[(min(ratios) - 3 * spread, max(ratios) + 3 * spread)] * 2
            + [(-160, 160), (-15, np.log(250)), (0, None)],
            constraints=[
                {
                    "type": "ineq",
                    "fun": lambda p: np.r_[p[-1] - residual(p), p[-1] + residual(p)],
                }
            ],
            options={"ftol": 1e-12, "maxiter": 350},
        )
        pars = fit.x[:4]
        val = max(abs(residual(fit.x)))
        if np.isfinite(val) and (best is None or val < best[0]):
            best = (val, pars)
    return best


def alternating_bound(residual, ids):
    score = residual[ids] * np.array([1, -1, 1, -1, 1])
    return max(0.0, np.min(score), np.min(-score))


def necessary(times, lo, hi):
    """Test monotonicity and all forced increments in either direction, with the matching time cross floor."""
    for lower, upper in [(lo, hi), (-hi, -lo)]:
        if np.any(np.maximum.accumulate(lower) > upper):
            continue
        valid = True
        for i, j, k, l in itertools.combinations(range(len(times)), 4):
            extreme = [upper[i], lower[j], upper[k], lower[l]]
            if (
                extreme[1] > extreme[0]
                and extreme[3] > extreme[2]
                and extreme[2] >= extreme[1]
            ) and cross(extreme) < time_cross(0, times[[i, j, k, l]]):
                valid = False
                break
        if valid:
            return True
    return False


def analyze(times, a, b, ea, eb):
    upper, pars = fit_candidate(times, a, b, ea, eb)
    assert np.all(b - upper * eb > 0)
    pred = projective_ratio(times, *pars)
    residual = signed_residual(pred, a, b, ea, eb)
    ids = list(itertools.combinations(range(len(times)), 5))
    bestfive = max(ids, key=lambda ix: alternating_bound(residual, list(ix)))
    alternate = alternating_bound(residual, list(bestfive))
    low, high = 0.0, upper + 1e-8
    assert necessary(times, *error_interval(a, b, ea, eb, high))
    for _ in range(35):
        mid = 0.5 * (low + high)
        if necessary(times, *error_interval(a, b, ea, eb, mid)):
            high = mid
        else:
            low = mid
    return {
        "times": times.tolist(),
        "central": (a / b).tolist(),
        "upper": upper,
        "alternating_lower": alternate,
        "necessary_lower": low,
        "lower": max(alternate, low),
        "gates": times[list(bestfive)].tolist(),
        "parameters": pars.tolist(),
        "residual": residual.tolist(),
        "predicted": pred.tolist(),
    }


def main():
    cases = {}
    for sample in ["4CzIPN", "2CzPN"]:
        for subset in ["all", 0, 1]:
            data = read_epr(sample, subset)
            cases[f"{sample}/{subset}"] = analyze(*data)
    ta_path = RESEARCH / "triplet-ta-spectra/bands.json"
    for panel, record in json.loads(ta_path.read_text()).items():
        group = record["groups"]["10-20-50-100-200-500-1000"]
        if not group["660"]["available"]:
            continue
        times = np.array([10.0, 20.0, 50.0, 100.0, 200.0, 500.0, 1000.0])
        for channel, trace in group.items():
            if channel == "660" or not trace["available"]:
                continue

            series = [group[v]["values"] for v in (channel, "660")]
            a, b = [
                np.array([row[str(int(t))]["mOD"] for t in times]) for row in series
            ]
            ea, eb = [
                np.array([row[str(int(t))]["error_mOD"] for t in times])
                for row in series
            ]
            assert np.all(ea > 0) and np.all(eb > 0)
            cases[f"TMCz-BO/{panel}/{channel}"] = analyze(times, a, b, ea, eb)
    result = {
        "example": exact_example(),
        "cases": cases,
        "ta_sha256": hashlib.sha256(ta_path.read_bytes()).hexdigest(),
    }
    (OUT / "gates.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    main()
