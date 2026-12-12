"""Optimize round-trip timing precision over the residence times of a fixed network."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json

import numpy as np
from scipy.linalg import solve
from scipy.optimize import minimize

from . import OUT
from .commute import current_coordinates, laplacian, path, round_trip


def optimum(weights, a, b):
    lap = laplacian(weights)
    h, keep, grounded, resistance = current_coordinates(lap, a, b)
    jumps = np.subtract.outer(h, h)
    energy = resistance / 2 * (weights * jumps**2).sum(axis=1)
    floor = 1 / 3 + resistance / 12 * np.sum(weights * jumps**4)
    return h, keep, grounded, resistance, energy, floor


def compare(weights, mass, a, b, fit=False):
    h, keep, grounded, resistance, energy, floor = optimum(weights, a, b)
    mu = mass / mass.sum()
    delta = mu - energy
    diff = delta[keep]
    penalty = (
        2 * diff @ solve(grounded, diff, assume_a="pos") / resistance
        if keep.any()
        else 0.0
    )
    mean, cv2 = round_trip(laplacian(weights) / mass[:, None], a, b)
    predicted = floor + penalty + 2 * (h @ delta) ** 2
    assert abs(cv2 - predicted) < 2e-9
    np.testing.assert_allclose([sum(energy), energy @ h], [1.0, 0.5], atol=5e-13)
    item = dict(
        nodes=len(mu),
        cv2=cv2,
        best=floor,
        energy=energy.tolist(),
        residual=cv2 - predicted,
        mean=mean,
    )
    if fit:

        def objective(x):
            return round_trip(laplacian(weights) / x[:, None], a, b)[1]

        opt = minimize(
            objective,
            np.full(len(mu), 1 / len(mu)),
            method="SLSQP",
            bounds=[(1.0e-7, 1.0)] * len(mu),
            constraints={"type": "eq", "fun": lambda x: sum(x) - 1},
            options={"ftol": 3e-14, "maxiter": 500},
        )
        assert opt.success and abs(opt.fun - floor) < 2e-7
        item.update(optimized=opt.fun, fitted_mass_error=max(abs(opt.x - energy)))
    return item


def main():
    rng = np.random.default_rng(822232)
    rows = []
    for n in (3, 5, 9, 17):
        for k in range(24):
            upper = np.triu(path(n) + rng.uniform(size=(n, n)) ** 3, 1)
            weights = upper + upper.T
            mass = np.exp(rng.uniform(-1.5, 1.5, n))
            rows.append(compare(weights, mass, 0, n - 1, fit=k < 3))
    spur = path(5)
    spur[3, 4] = spur[4, 3] = 0.0
    spur[1, 4] = spur[4, 1] = 1.0
    dangling = compare(spur, np.ones(5), 0, 3, fit=True)

    # Reference (separate from the optimizer): commute probabilities under Laplace killing
    # are products of two first-hit transforms obtained from reduced generators.
    def survivor_cv2(n, shift):
        weights = path(n)
        mass = np.ones(n)
        mass[[0, -1]] = 0.5
        gen = laplacian(weights) / mass[:, None]
        reduced = gen[:-1, :-1] + shift * np.eye(n - 1)
        hit = solve(reduced, -gen[:-1, -1])
        first = solve(reduced, hit)
        second = 2 * solve(reduced, first)
        return (second[0] / hit[0] - (first[0] / hit[0]) ** 2) / (
            2 * (first[0] / hit[0]) ** 2
        )

    survival = [
        dict(shift=s, conditional_cv2=survivor_cv2(4, s))
        for s in (0.0, 1.0, 5.0, 20.0, 1000.0)
    ]
    out = dict(networks=rows, dangling=dangling, survival_selection=survival)
    (OUT / "clock-optimum.json").write_text(
        json.dumps(out, indent=2, allow_nan=False) + "\n"
    )
    print(
        "identity error",
        max(abs(r["residual"]) for r in rows),
        "optimization error",
        max(abs(r["optimized"] - r["best"]) for r in rows if "optimized" in r),
        survival,
    )


if __name__ == "__main__":
    main()
