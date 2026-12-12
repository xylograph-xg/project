"""Stationary entrance-state sampling for cycles between two observed sets."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json
import numpy as np
from scipy.linalg import solve
from scipy.optimize import minimize

from . import OUT
from .commute import laplacian


def hit_matrices(lap, mass, start, target):
    keep = np.setdiff1d(np.arange(len(lap)), target)
    reduced = lap[np.ix_(keep, keep)]
    conditional = solve(reduced, -lap[np.ix_(keep, target)], assume_a="pos")
    first = solve(reduced, mass[keep, None] * conditional, assume_a="pos")
    second = solve(reduced, 2 * mass[keep, None] * first, assume_a="pos")
    loc = np.searchsorted(keep, start)
    return conditional[loc], first[loc], second[loc]


def cycle(weights, mass, a, b):
    lap = laplacian(weights)
    p, f, f2 = hit_matrices(lap, mass, a, b)
    q, r, r2 = hit_matrices(lap, mass, b, a)
    trans = p @ q
    fixed = trans.T - np.eye(len(a))
    fixed[-1] = 1.0
    rhs = np.zeros(len(a))
    rhs[-1] = 1.0
    entrance = solve(fixed, rhs)
    mean = entrance @ (f @ q + p @ r).sum(axis=1)
    second = entrance @ (f2 @ q + 2 * f @ r + p @ r2).sum(axis=1)
    return mean, second / mean**2 - 1


def optimum(weights, a, b):
    # At fixed conductances, both elapsed legs are linear in a common vector of holding masses
    # along a given embedded jump history; hence their variance is a positive quadratic form.
    n = len(weights)
    basis = np.eye(n)
    diagonal = np.array([cycle(weights, e, a, b)[1] for e in basis])
    form = np.diag(diagonal)
    for i in range(n):
        for j in range(i):
            val = cycle(weights, (basis[i] + basis[j]) / 2, a, b)[1]
            form[i, j] = form[j, i] = 2 * val - (diagonal[i] + diagonal[j]) / 2
    result = minimize(
        lambda x: x @ form @ x,
        np.ones(n) / n,
        jac=lambda x: 2 * form @ x,
        method="SLSQP",
        bounds=[(0.0, 1.0)] * n,
        constraints={"type": "eq", "fun": lambda x: x.sum() - 1},
        options={"ftol": 1e-12},
    )
    assert result.success
    return result.x, result.fun


def main():
    rng = np.random.default_rng(127219)
    best = None
    for n in (4, 5, 7):
        for _ in range(55):
            upper = np.triu(np.exp(rng.uniform(-3, 3, (n, n))), 1)
            w = upper + upper.T
            a = np.array([0, 1])
            b = np.array([n - 2, n - 1])
            m, val = optimum(w, a, b)
            if best is None or val < best["cv2"]:
                best = dict(
                    n=n,
                    cv2=val,
                    weights=w.tolist(),
                    mass=m.tolist(),
                    a=a.tolist(),
                    b=b.tolist(),
                )
    print(best)
    (OUT / "endpoint-sets.json").write_text(json.dumps(best, indent=2) + "\n")


if __name__ == "__main__":
    main()
