"""Contrast-space information retained with a joint quadratic error budget."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import itertools
import json

import numpy as np
from scipy.linalg import null_space, solve_triangular
from theory_lab.observable_consistency.spectra import OUT, read_traces
from theory_lab.spectral_channel_bounds import BINS


def distance(y, design, cov):
    # Check the whitened least-squares distance against orthogonal contrasts.
    chol = np.linalg.cholesky(cov)
    z = solve_triangular(chol, y, lower=True)
    a = solve_triangular(chol, design, lower=True)
    b = np.linalg.lstsq(a, z, rcond=None)[0]
    direct = np.linalg.norm(z - a @ b)
    L = null_space(design.T).T
    residual = L @ y
    projected = np.sqrt(residual @ np.linalg.solve(L @ cov @ L.T, residual))
    assert np.isclose(direct, projected, atol=1e-10)
    return float(projected)


def bands_at_nominal_peak(trace):
    x, y = trace
    edges = x[np.argmax(y)] + BINS
    result = []
    for left, right in itertools.pairwise(edges):
        nodes = np.r_[left, x[(x > left) & (x < right)], right]
        result.append(np.trapezoid(np.interp(nodes, x, y), nodes))
    return np.array(result)


def main():
    traces = read_traces()
    y = np.log(
        bands_at_nominal_peak(traces["Mes_D3"])
        / bands_at_nominal_peak(traces["Mes_D2"])
    )
    distances = []
    for n in (2, 3, 6):
        for ids in itertools.combinations(range(6), n):
            selection = y[list(ids)]
            radius = distance(selection, np.ones((n, 1)), np.eye(n))
            distances.append({"bands": [i + 1 for i in ids], "radius": radius})
    best = [
        max((r for r in distances if len(r["bands"]) == n), key=lambda r: r["radius"])
        for n in (2, 3, 6)
    ]
    for r in best:
        r["retained_radius"] = r["radius"] / best[-1]["radius"]
    rng = np.random.default_rng(671)
    for n in (4, 7, 13):
        design = rng.normal(size=(n, 3))
        factor = rng.normal(size=(n, n))
        cov = np.eye(n) + factor @ factor.T
        joint = cov + design @ np.diag([3.0, 8.0, 16.0]) @ design.T
        obs = rng.normal(size=n)
        assert np.isclose(distance(obs, design, cov), distance(obs, design, joint))
    analytic = []
    for n in (4, 8, 16):
        y0 = (-1.0) ** np.arange(n)
        for rho in (-0.05, 0.0, 0.5, 0.9):
            cov = (1 - rho) * np.eye(n) + rho * np.ones((n, n))
            total = distance(y0, np.ones((n, 1)), cov)
            assert np.isclose(total, np.sqrt(n / (1 - rho)))
            pair = distance(y0[:2], np.ones((2, 1)), cov[:2, :2])
            analytic.append(
                {
                    "n": n,
                    "rho": rho,
                    "full": total,
                    "pair": pair,
                    "retained": pair / total,
                }
            )
    result = {
        "status": "development",
        "nominal_log_ratios": y.tolist(),
        "budget": "Euclidean with unit diagonal, fixed relative peak coordinates",
        "best": best,
        "counterexample": analytic,
    }
    (OUT / "covariance.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n"
    )
    print(best)


if __name__ == "__main__":
    main()
