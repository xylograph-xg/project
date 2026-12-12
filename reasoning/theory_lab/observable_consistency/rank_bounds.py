"""Bound entrywise error needed to lower the dimension of a multiband gate matrix."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import itertools
import json

import numpy as np
from theory_lab.observable_consistency.gates import OUT
from scipy.optimize import linprog, minimize


def triple_distance(x):
    best = np.inf
    for signs in itertools.product([1, -1], repeat=2):
        design = x * np.array([1, *signs])
        rows = np.vstack([design, -design])
        lp = linprog(
            [0, 0, 0, 1],
            A_ub=np.column_stack([rows, -np.ones(len(rows))]),
            b_ub=np.zeros(len(rows)),
            A_eq=[[1, 1, 1, 0]],
            b_eq=[1],
            bounds=(0, None),
        )
        if not lp.success:
            raise RuntimeError(lp.message)
        best = min(best, lp.fun)
    return best


def rank_two(x):
    cols = list(itertools.combinations(range(x.shape[1]), 3))
    lower = max((triple_distance(x[:, ids]), ids) for ids in cols)
    u, s, v = np.linalg.svd(x, full_matrices=False)
    rows, columns = x.shape
    init = np.r_[
        (u[:, :2] * np.sqrt(s[:2])).ravel(),
        (np.sqrt(s[:2])[:, None] * v[:2]).ravel(),
        0.0,
    ]

    def factors(p):
        return p[: 2 * rows].reshape(rows, 2), p[2 * rows : -1].reshape(2, columns)

    def differences(p):
        a, b = factors(p)
        err = (x - a @ b).ravel()
        return np.r_[p[-1] - err, p[-1] + err]

    def jac(p):
        a, b = factors(p)
        delta = np.column_stack(
            [np.kron(np.eye(rows), b.T), np.kron(a, np.eye(columns))]
        )
        return np.column_stack(
            [np.vstack([delta, -delta]), np.ones(2 * rows * columns)]
        )

    a, b = factors(init)
    init[-1] = max(abs(x - a @ b).ravel())
    fit = minimize(
        lambda p: p[-1],
        init,
        method="SLSQP",
        jac=lambda p: np.r_[np.zeros(len(p) - 1), 1.0],
        constraints=[{"type": "ineq", "fun": differences, "jac": jac}],
        options={"ftol": 1e-11, "maxiter": 500},
    )
    a, b = factors(fit.x)
    upper = float(np.max(np.abs(x - a @ b)))
    assert lower[0] < upper + 1e-7
    return {
        "lower": lower[0],
        "lower_columns": lower[1],
        "upper": upper,
        "left_factor": a.tolist(),
        "right_factor": b.tolist(),
    }


if __name__ == "__main__":
    records = json.loads((OUT / "modes.json").read_text())["development"]
    result = {
        r["sample"]: rank_two(np.array(r["raw_whitened"])[:, :5]) for r in records
    }
    (OUT / "rank-bounds.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n"
    )
