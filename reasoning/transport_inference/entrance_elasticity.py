"""Search the local equivalent of every frequency ratio for the original state count."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json

import numpy as np
from scipy.optimize import minimize

from .entrance_cycles import GRAPHS, RUN, matrices, phase_law


def margin(graph, x, count, killing):
    n, a, b, edges = graph
    dim = n + len(edges) - 2
    w, m, a, b = matrices(graph, x[:dim])
    nu, loc, op, sink, mean = phase_law(w, m, a, b)
    s = np.exp(x[dim]) / mean
    if killing:
        k = np.exp(x[dim + 1 :]) / mean
        op += np.diag(np.r_[np.delete(k, b), np.delete(k, a)])
    resolvent = op + s * np.eye(len(op))
    f = np.linalg.solve(resolvent, sink)
    g = nu @ f[loc]
    elasticity = s * (nu @ np.linalg.solve(resolvent, f)[loc]) / g
    t = np.arccosh(1 / np.sqrt(g))
    limit = t if count is None else 2 * count * np.tanh(t / (2 * count))
    gap = np.sqrt(1 - g) * limit - elasticity
    return float(gap / (1 - g) ** 2), float(g), float(elasticity)


def main():
    rng = np.random.default_rng(122879)
    graphs = dict(GRAPHS)
    for n in (6, 8, 12):
        # The first and last vertices can trap time on opposite phases.
        graphs[f"slow-{n}"] = (
            n,
            [1, n - 1],
            [0, n - 2],
            [(i, i + 1) for i in range(n - 1)],
        )
        graphs[f"ladder-{n}"] = (
            n,
            [0, n // 2],
            [n // 2 - 1, n - 1],
            [(i, i + 1) for i in range(n - 1) if i != n // 2 - 1]
            + [(i, i + n // 2) for i in range(n // 2)],
        )
    rows = []
    for name, graph in graphs.items():
        n, _a, _b, edges = graph
        for killed in (False, True):
            bounds = (
                [(-4.5, 4.5)] * (n + len(edges) - 2)
                + [(-2.7, 4.0)]
                + ([(-7.0, 3.0)] * n if killed else [])
            )
            sample = rng.uniform(*np.array(bounds).T, size=(120, len(bounds)))
            for length in (n - 1, None):

                def objective(x, graph=graph, length=length, killed=killed):
                    return margin(graph, x, length, killed)[0]

                scores = np.array([objective(x) for x in sample])
                idx = int(scores.argmin())
                sol = minimize(
                    objective,
                    sample[idx],
                    method="L-BFGS-B",
                    bounds=bounds,
                    options={"maxiter": 65, "ftol": 1e-12},
                )
                val, g, elasticity = margin(graph, sol.x, length, killed)
                rows.append(
                    {
                        "graph": name,
                        "killed": killed,
                        "n": length,
                        "random_min": float(min(scores)),
                        "minimum": val,
                        "g": g,
                        "elasticity": elasticity,
                        "params": sol.x.tolist(),
                        "converged": bool(sol.success),
                    }
                )
        print(name, min(r["minimum"] for r in rows if r["graph"] == name), flush=True)
    (RUN / "elasticity-scan.json").write_text(
        json.dumps(rows, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    main()
