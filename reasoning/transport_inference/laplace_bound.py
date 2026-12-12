"""All positive Laplace weights for a reversible single-vertex commute time."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json

import numpy as np
from scipy.linalg import solve

from . import OUT
from .commute import laplacian, path, round_trip


def laplace_floor(mean_shift, edges):
    phase = 2 * edges * np.arcsinh(np.sqrt(mean_shift) / (2 * edges))
    return np.cosh(phase) ** -2


def endpoint_dtn(h, a, b):
    sites = [a, b]
    other = np.setdiff1d(np.arange(len(h)), sites)
    reduced = h[np.ix_(sites, sites)].copy()
    if len(other):
        cross = h[np.ix_(other, sites)]
        reduced -= cross.T @ solve(h[np.ix_(other, other)], cross, assume_a="pos")
    return reduced, other


def target_transform(h, start, target):
    keep = np.arange(len(h)) != target
    result = solve(h[np.ix_(keep, keep)], -h[keep, target], assume_a="gen")
    return result[np.count_nonzero(keep[:start])]


def evaluate(w, m, a, b, shifts):
    n = len(m)
    lap = laplacian(w)
    mean, _ = round_trip(lap / m[:, None], a, b)
    rows = []
    for scaled in shifts:
        s = scaled / mean
        h = lap + s * np.diag(m)
        k, other = endpoint_dtn(h, a, b)
        gamma = target_transform(h, a, b) * target_transform(h, b, a)
        floor = laplace_floor(scaled, n - 1)
        off = -k[0, 1]
        phase = np.arccosh(np.sqrt(k[0, 0] * k[1, 1]) / off)
        np.testing.assert_allclose(gamma, 1 / np.cosh(phase) ** 2, rtol=4e-12)
        assert gamma >= floor * (1 - 4e-12)
        cell_sum = 0.0
        for sign in (1, -1):
            f = np.empty(n)
            f[a] = 1.0
            f[b] = np.exp(sign * phase) * np.sqrt(k[0, 0] / k[1, 1])
            if len(other):
                f[other] = solve(
                    h[np.ix_(other, other)],
                    -h[np.ix_(other, [a, b])] @ f[[a, b]],
                    assume_a="pos",
                )
            logf = np.log(f)
            grad = np.subtract.outer(logf, logf)
            cell_sum += np.sum(w * 2 * np.sinh(grad / 2) ** 2)
        energy_error = abs(cell_sum / (2 * s * m.sum()) - 1)
        assert energy_error < 2e-10
        rows.append(
            dict(scaled=scaled, gamma=gamma, lower=floor, energy_error=energy_error)
        )
    return rows


def main():
    rng = np.random.default_rng(120203)
    rows = []
    sharp = []
    shifts = [0.05, 0.4, 1.0, 3.0, 12.0, 50.0]
    for n in (2, 3, 5, 8, 17):
        m = np.ones(n)
        m[[0, -1]] = 0.5
        eq = evaluate(path(n), m, 0, n - 1, shifts)
        assert max(abs(x["gamma"] / x["lower"] - 1) for x in eq) < 4e-12
        sharp.append(dict(n=n, checks=eq))
        for _ in range(12):
            upper = np.triu(
                np.exp(rng.uniform(-2, 2, (n, n)))
                * ((rng.uniform(size=(n, n)) < 0.18) | (path(n) > 0)),
                1,
            )
            w = upper + upper.T
            ab = rng.choice(n, 2, replace=False)
            rows.append(
                dict(
                    n=n, checks=evaluate(w, np.exp(rng.uniform(-2, 2, n)), *ab, shifts)
                )
            )
    (OUT / "laplace-checks.json").write_text(
        json.dumps(dict(random=rows, sharp=sharp), indent=2) + "\n"
    )
    print(
        "Floquet energy identity max relative error",
        max(x["energy_error"] for row in rows + sharp for x in row["checks"]),
    )


if __name__ == "__main__":
    main()
