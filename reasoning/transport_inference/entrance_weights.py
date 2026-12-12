"""Finite-frequency search, checked against separate first-entrance resolvents."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json

import numpy as np
from scipy.optimize import minimize

from .commute import laplacian
from .entrance_cycles import GRAPHS, RUN, matrices, phase_law
from .frequency_ratio import lower_second


def weight_pair(graph, params, with_loss, ratio):
    count = len(graph[-1]) + graph[0] - 2
    w, m, a, b = matrices(graph, params[:count])
    lap = laplacian(w)
    nu, loc, op, sink, mean = phase_law(w, m, a, b)
    s = np.exp(params[count]) / mean
    k = np.exp(params[count + 1 :]) / mean if with_loss else np.zeros_like(m)
    nodes = np.arange(len(m))
    first, back = (np.setdiff1d(nodes, target) for target in (b, a))
    killed = op + np.diag(np.r_[k[first], k[back]])

    def at(z):
        return nu @ np.linalg.solve(killed + z * np.eye(len(op)), sink)[loc]

    x, y = at(s), at(ratio * s)
    length = len(m) - len(a) - len(b) + 1
    # Signed log ratio resolves small transforms; order-one values also checked in raw units.
    bounds = [lower_second(x, ratio, d) for d in (length, len(m) - 1, None)]
    gaps = np.log(y / np.array(bounds))
    return gaps, (x, y), (lap, m, a, b, nu, k, s)


def independent(arguments, ratio):
    lap, m, a, b, nu, k, s = arguments

    def leg(start, target, shift):
        keep = np.setdiff1d(np.arange(len(m)), target)
        h = lap[np.ix_(keep, keep)] + np.diag(m[keep] * (shift + k[keep]))
        return np.linalg.solve(h, -lap[np.ix_(keep, target)])[
            np.searchsorted(keep, start)
        ]

    def at(shift):
        return nu @ leg(a, b, shift) @ leg(b, a, shift) @ np.ones(len(a))

    return np.array([at(s), at(ratio * s)])


def main():
    rng = np.random.default_rng(69524)
    records = []
    for name, graph in GRAPHS.items():
        n = graph[0]
        for killed in (False, True):
            count = n + len(graph[-1]) - 2
            bounds = (
                [(-5, 5)] * count + [(-2.5, 3.5)] + ([(-7, 3)] * n if killed else [])
            )
            params = rng.uniform(*np.array(bounds).T, size=(120, len(bounds)))
            for ratio in (1.6, 4.0, 11.0):
                values = [weight_pair(graph, x, killed, ratio) for x in params]
                minima = np.min([v[0] for v in values], axis=0)
                idx = np.argmin([v[0][0] for v in values])

                def target(x, graph=graph, killed=killed, ratio=ratio):
                    return weight_pair(graph, x, killed, ratio)[0][0]

                opt = minimize(
                    target,
                    params[idx],
                    method="L-BFGS-B",
                    bounds=bounds,
                    options={"maxiter": 100, "ftol": 1e-12},
                )
                gaps, (g, g2), args = weight_pair(graph, opt.x, killed, ratio)
                error = np.max(abs(independent(args, ratio) / [g, g2] - 1))
                assert error < 2e-7
                records.append(
                    {
                        "graph": name,
                        "killed": killed,
                        "ratio": ratio,
                        "random_min": minima.tolist(),
                        "opt": gaps.tolist(),
                        "params": opt.x.tolist(),
                        "g1": g,
                        "g2": g2,
                        "independent_error": error,
                        "converged": bool(opt.success),
                    }
                )
        print(name, min(r["opt"][0] for r in records if r["graph"] == name), flush=True)
    data = {
        "seed": 69524,
        "random_per_topology_loss": 120,
        "log_gaps": ["internal+1", "N-1", "universal"],
        "records": records,
    }
    (RUN / "frequency-scan.json").write_text(
        json.dumps(data, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    main()
