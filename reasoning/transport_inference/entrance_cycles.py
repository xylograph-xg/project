"""Single alternating entrance cycles on networks with unresolved endpoints."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json

import numpy as np
from scipy.optimize import minimize

from . import OUT
from .commute import laplacian
from .endpoint_sets import cycle
from .frequency_ratio import lower_second

RUN = OUT / "entrance-cycles"
# First and last groups are endpoint sets. Edges are undirected.
GRAPHS = {
    "pendant": (5, [0, 1], [4], [(0, 2), (1, 2), (2, 3), (3, 4)]),
    "parallel": (6, [0, 1], [4, 5], [(0, 2), (1, 3), (2, 4), (3, 5), (0, 1), (4, 5)]),
    "bridge": (6, [0, 1], [4, 5], [(0, 2), (1, 2), (2, 3), (3, 4), (3, 5), (1, 5)]),
    "partition": (4, [0, 1], [2, 3], [(0, 1), (0, 2), (1, 3), (2, 3)]),
    "unequal": (5, [0, 1], [3, 4], [(0, 2), (2, 3), (1, 4), (0, 1), (3, 4)]),
    "buried": (5, [0, 1], [4], [(0, 1), (1, 2), (2, 3), (3, 4)]),
}


def matrices(graph, logs):
    n, a, b, edges = graph
    w = np.zeros((n, n))
    i, j = np.array(edges).T
    w[i, j] = w[j, i] = np.exp(np.r_[0, logs[: len(edges) - 1]])
    mass = np.exp(np.r_[0, logs[len(edges) - 1 :]])
    return w, mass, np.array(a), np.array(b)


def phase_law(weights, mass, a, b):
    lap = laplacian(weights)
    nodes = np.arange(len(mass))
    core = np.setdiff1d(nodes, np.r_[a, b])
    h = np.zeros(len(mass))
    h[b] = 1
    h[core] = np.linalg.solve(
        lap[np.ix_(core, core)], weights[np.ix_(core, b)].sum(axis=1)
    )
    current = (weights @ h)[a]
    nu = current / current.sum()
    first = np.setdiff1d(nodes, b)
    last = np.setdiff1d(nodes, a)
    rate = -lap / mass[:, None]
    link = np.zeros((len(first), len(last)))
    link[:, np.searchsorted(last, b)] = rate[np.ix_(first, b)]
    operator = -np.block(
        [
            [rate[np.ix_(first, first)], link],
            [np.zeros(link.T.shape), rate[np.ix_(last, last)]],
        ]
    )
    absorb = np.r_[np.zeros(len(first)), rate[np.ix_(last, a)].sum(axis=1)]
    return nu, np.searchsorted(first, a), operator, absorb, mass.sum() / current.sum()


def stats(graph, logs, reset=False, smean=0.75):
    w, mass, a, b = matrices(graph, logs)
    nu, loc, op, sink, palm_mean = phase_law(w, mass, a, b)
    if reset:
        nu = np.eye(len(a))[0]
    t = np.linalg.solve(op, np.ones(len(op)))
    mean = nu @ t[loc]
    cv2 = 2 * (nu @ np.linalg.solve(op, t)[loc]) / mean**2 - 1
    s = smean / mean
    g, g4 = [
        nu @ np.linalg.solve(op + shift * np.eye(len(op)), sink)[loc]
        for shift in (s, 4 * s)
    ]
    n, a, b, _edges = graph
    lengths = (n - 1, n - len(a) - len(b) + 1)
    return (
        np.array(
            [
                cv2,
                *(cv2 - (1 / 3 + 1 / (6 * d * d)) for d in lengths),
                *(g4 - lower_second(g, 4, d) for d in (*lengths, None)),
            ]
        ),
        mean,
        palm_mean,
    )


def main():
    rng = np.random.default_rng(62002)
    records = {}
    for name, graph in GRAPHS.items():
        dims = graph[0] + len(graph[-1]) - 2
        # Keep both conductances and masses free, fixing their two common scales.
        trials = rng.uniform(-6, 6, (160, dims))
        trials[0] = 0
        out = {}
        for reset in (False, True):
            samples = np.array([stats(graph, x, reset)[0] for x in trials])
            best = {}
            for col in (0, 4):

                def objective(x, graph=graph, reset=reset, col=col):
                    return stats(graph, x, reset)[0][col]

                starts = np.argsort(samples[:, col])[:2]
                solutions = [
                    minimize(
                        objective,
                        trials[idx],
                        method="L-BFGS-B",
                        bounds=[(-6, 6)] * dims,
                        options={"maxiter": 110, "ftol": 1e-13, "gtol": 1e-8},
                    )
                    for idx in starts
                ]
                sol = min(solutions, key=lambda v: v.fun)
                values, mean, palm = stats(graph, sol.x, reset)
                best[str(col)] = {
                    "metrics": values.tolist(),
                    "log_parameters": sol.x.tolist(),
                    "converged": bool(sol.success),
                    "message": str(sol.message),
                    "mean": mean,
                    "stationary_mean": palm,
                }
            out["reset" if reset else "entrance"] = {
                "random_min": samples.min(axis=0).tolist(),
                "optima": best,
            }
        # The joint-time moments in endpoint_sets use two separate Dirichlet problems.
        errors = []
        for x in trials[:12]:
            w, mass, a, b = matrices(graph, x)
            mean, cv2 = cycle(w, mass, a, b)
            vals, actual, expected = stats(graph, x)
            errors.append(
                max(
                    abs(actual / mean - 1),
                    abs(actual / expected - 1),
                    abs(vals[0] - cv2) / (1 + cv2),
                )
            )
        out["relative_check"] = max(errors)
        records[name] = out
        print(
            name,
            {
                key: [out[key]["optima"][str(i)]["metrics"][i] for i in (0, 4)]
                for key in ("entrance", "reset")
            },
            flush=True,
        )
    data = {
        "seed": 62002,
        "random_per_graph": 160,
        "log_box": [-6, 6],
        "s_times_mean": 0.75,
        "metrics": [
            "cv2",
            "cv_gap_N",
            "cv_gap_internal",
            "laplace_gap_N",
            "laplace_gap_internal",
            "laplace_gap_universal",
        ],
        "graphs": records,
    }
    (RUN / "network-scan.json").write_text(
        json.dumps(data, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    main()
