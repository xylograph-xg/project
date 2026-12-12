"""Bound the baseline amplitude required to explain a multiband series at fixed noise."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import itertools
import json

import numpy as np
from theory_lab.observable_consistency.background import dependence
from theory_lab.observable_consistency.bf2 import RUN
from scipy.optimize import linprog, minimize


def short_budget(x, d, eps):
    n = x.shape[1]
    if dependence(x, np.empty((n, 0)))[0] <= eps:
        return 0.0
    # Orient and scale w so d'w=1, then w=z*sign with nonnegative z.
    # Independent reading errors can absorb eps*sum(z) in each band.
    best = np.inf
    for signs in itertools.product([1, -1], repeat=n):
        wsign = np.array(signs)
        A = np.vstack([x * wsign, -x * wsign]) - eps
        lp = linprog(
            [*np.zeros(n), 1.0],
            A_ub=np.column_stack([A, -np.ones(len(A))]),
            b_ub=np.zeros(len(A)),
            A_eq=[[*list(d * wsign), 0.0]],
            b_eq=[1.0],
            bounds=(0, None),
        )
        if lp.status == 2:
            continue
        if not lp.success:
            raise RuntimeError(lp.message)
        w = lp.x[:-1] * wsign
        assert (
            abs(d @ w - 1) < 1e-7
            and np.max(abs(x @ w)) - eps * sum(abs(w)) <= lp.fun + 1e-7
        )
        best = min(best, lp.fun)
    return float(best)


def full_budget(x, d, eps, initial):
    rows, cols = x.shape
    a0, b0, c0 = [np.array(v) for v in initial]
    rank = a0.shape[1]
    stop = rows * rank
    end = stop + rank * cols

    def unpack(p):
        return p[:stop].reshape(rows, rank), p[stop:end].reshape(rank, cols), p[end:-1]

    def residual(p):
        a, b, c = unpack(p)
        return (x - a @ b - c[:, None] * d).ravel()

    def cons(p):
        err = residual(p)
        c = p[end:-1]
        return np.r_[eps - 5e-10 - err, eps - 5e-10 + err, p[-1] - c, p[-1] + c]

    def jac(p):
        a, b, _ = unpack(p)
        model = np.column_stack(
            [
                np.kron(np.eye(rows), b.T),
                np.kron(a, np.eye(cols)),
                np.kron(np.eye(rows), d[:, None]),
                np.zeros(rows * cols),
            ]
        )
        bound = np.column_stack([np.zeros((rows, end)), np.eye(rows), np.zeros(rows)])
        limit = np.zeros_like(bound)
        limit[:, -1] = 1
        return np.vstack([model, -model, limit - bound, limit + bound])

    start = np.r_[a0.ravel(), b0.ravel(), c0.ravel(), max(abs(c0.ravel()))]
    opt = minimize(
        lambda p: p[-1],
        start,
        jac=lambda p: np.r_[np.zeros(len(p) - 1), 1.0],
        constraints=[{"type": "ineq", "fun": cons, "jac": jac}],
        method="SLSQP",
        options={"ftol": 1e-11, "maxiter": 1000},
    )
    candidates = [p for p in [start, opt.x] if np.max(abs(residual(p))) <= eps]
    best = min(candidates, key=lambda p: max(abs(p[end:-1])))
    a, b, c = unpack(best)
    return {
        "upper": float(max(abs(c))),
        "attained_error": float(max(abs(residual(best)))),
        "spectrum": a.tolist(),
        "weights": b.tolist(),
        "baseline": c.tolist(),
    }


def main():
    data = json.loads((RUN / "bands.json").read_text())["panels"]
    free = json.loads((RUN / "results.json").read_text())
    out = {}
    for panel, tolerances in [("Figure 2a", [0.05, 0.10]), ("Figure 2c", [0.01, 0.02])]:
        raw = np.array(data[panel]["mean_intensity"])
        peaks = np.max(abs(raw), axis=0)
        x = raw / peaks
        d = max(peaks) / peaks
        cnd = next(r for r in free[panel]["conditions"] if r["r"] == 2 and r["q"] == 1)[
            "complete"
        ]
        if cnd["fit"] is not None:
            a, b, c = [np.array(v) for v in cnd["fit"]]
            c *= min(peaks) / max(peaks)
        else:
            # Exactly r+q+1 columns; correct the dependence, then factor out the offset.
            w = np.array(cnd["weights"])
            corrected = x - np.outer(x @ w, np.sign(w))
            c = corrected @ d / (d @ d)
            u, s, v = np.linalg.svd(corrected - c[:, None] * d, full_matrices=False)
            a, b = u[:, :2], s[:2, None] * v[:2]
        rows = []
        for eps in tolerances:
            all_lower = [
                (short_budget(x[:, ix], d[list(ix)], eps), ix)
                for ix in itertools.combinations(range(x.shape[1]), 3)
            ]
            lower, ix = max(all_lower)
            upper = full_budget(x, d, eps, [a, b, c])
            assert lower <= upper["upper"] + 1e-7
            rows.append(dict(reading_error=eps, lower=lower, gates=ix, **upper))
            print(panel, eps, lower, upper["upper"], upper["attained_error"])
        out[panel] = rows
    (RUN / "bias-budget.json").write_text(
        json.dumps(out, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    main()
