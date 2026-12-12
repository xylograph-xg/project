"""Independent exact and floating-point checks of entrance-event variance and reset examples."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json

import numpy as np
import sympy as sy

from .commute import laplacian
from .endpoint_sets import hit_matrices
from .entrance_cycles import GRAPHS, RUN, matrices, phase_law
from .frequency_ratio import lower_second


def variance_check(w, mass, a, b):
    lap = laplacian(w)
    nu, _loc, op, _, mean = phase_law(w, mass, a, b)
    nodes = np.arange(len(w))
    keep = np.setdiff1d(nodes, b)
    back = np.setdiff1d(nodes, a)
    interior = np.setdiff1d(keep, a)
    h = np.zeros(len(w))
    h[b] = 1
    h[interior] = np.linalg.solve(
        lap[np.ix_(interior, interior)], w[np.ix_(interior, b)].sum(axis=1)
    )
    cap = (w @ h)[a].sum()
    t = np.linalg.solve(op, np.ones(len(op))) / mean
    v = np.zeros(len(w))
    v[back] = t[len(keep) :]
    u = v.copy()
    u[keep] = t[: len(keep)]
    d = u - v
    start_var = nu @ ((u[a] - 1) ** 2)
    i, j = np.nonzero(np.triu(w, 1))
    z = (h[i] + h[j]) / 2
    energy = (
        2
        / cap
        * np.sum(w[i, j] * ((1 - z) * (u[i] - u[j]) ** 2 + z * (v[i] - v[j]) ** 2))
    )
    residual = 2 / cap * np.sum(w[i, j] * z * (1 - z) * (d[i] - d[j]) ** 2)
    levels = np.unique(np.round(h, 12))
    spacings = np.diff(levels)
    cut_error = 0.0
    for mid in (levels[1:] + levels[:-1]) / 2:
        left = h < mid
        flux = (lap @ d)[left].sum()
        cut_error = max(cut_error, abs(flux / cap - 1))
    p, f, f2 = hit_matrices(lap, mass, a, b)
    q, r, r2 = hit_matrices(lap, mass, b, a)
    et = nu @ (f @ q + p @ r).sum(axis=1)
    v2 = nu @ (f2 @ q + 2 * f @ r + p @ r2).sum(axis=1) / et**2 - 1
    floor = 1 / 3 + np.sum(spacings**3) / 6
    assert residual >= floor - 1e-7 and start_var + energy >= residual - 1e-7
    return {
        "cv2": v2,
        "floor": floor,
        "residual": residual,
        "start_variance": start_var,
        "second_moment_error": abs(v2 - start_var - energy) / (1 + v2),
        "cut_error": cut_error,
        "invariant_error": max(abs(nu @ p @ q - nu)),
        "mean_error": abs(et / mean - 1),
    }


def set_transform(lap, mass, a, b, s):
    keep = [i for i in range(len(mass)) if i not in b]
    block = (lap + sy.diag(*mass) * s).extract(keep, keep)
    return (-block.inv() * lap.extract(keep, b)).extract(
        [keep.index(i) for i in a], range(len(b))
    )


def exact_reset():
    # A={0,1,2}, B={3}. The last state returns to 2 at unit rate.
    w = sy.zeros(4)
    for i, conductance in enumerate([1, 10, 100]):
        w[i, i + 1] = w[i + 1, i] = conductance
    m = [1, 10, 100, 100]
    lap = sy.diag(*list(w * sy.ones(4, 1))) - w
    s = sy.symbols("s")
    a, b = [0, 1, 2], [3]
    kernel = set_transform(lap, m, a, b, s) * set_transform(lap, m, b, a, s)
    law = kernel * sy.ones(3, 1)
    ans = {}
    for key, i in (("prepared", 0), ("entrance", 2)):
        g = sy.factor(law[i])
        et = -g.diff(s).subs(s, 0)
        cv = g.diff(s, 2).subs(s, 0) / et**2 - 1
        # Independently solve the backward equations on the two consecutive phases.
        rate = -sy.diag(*[1 / sy.Integer(x) for x in m]) * lap
        op = (
            -rate[:3, :3]
            .row_join(rate[:3, 3:])
            .col_join(sy.Matrix([[0, 0, 0, rate[3, 3]]]))
        )
        first = op.inv() * sy.ones(4, 1)
        second = 2 * op.inv() * first
        assert et == first[i] and cv == second[i] / et**2 - 1
        g1 = g.subs(s, sy.Rational(1, 8))
        g4 = g.subs(s, sy.Rational(1, 2))
        gap = g4 - (g1 / (2 - g1)) ** 2
        assert (gap < 0) == (key == "prepared")
        ans[key] = {
            k: str(v)
            for k, v in {
                "transform": g,
                "mean": et,
                "cv2": cv,
                "g1": g1,
                "g4": g4,
                "gap": gap,
            }.items()
        }
    return ans


def main():
    rng = np.random.default_rng(935)
    rows = []
    for _ in range(30):
        for graph in GRAPHS.values():
            params = rng.uniform(-4, 4, graph[0] + len(graph[-1]) - 2)
            rows.append(variance_check(*matrices(graph, params)))
    # Split each endpoint of an optimal path with arbitrary probability masses.
    equality = []
    for d in (1, 2, 3, 5, 8):
        groups = [[0, 1]] + [[i + 1] for i in range(1, d)] + [[d + 1, d + 2]]
        mass = np.ones(d + 3)
        w = np.zeros((len(mass), len(mass)))
        for i, group in enumerate(groups):
            frac = [0.25, 0.75] if len(group) == 2 else [1.0]
            mass[group] = np.array(frac) * (0.5 if len(group) == 2 else 1)
            if i:
                prev = groups[i - 1]
                weights = np.outer(mass[prev] / mass[prev].sum(), frac)
                w[np.ix_(prev, group)] = weights
                w[np.ix_(group, prev)] = weights.T
        a, b = map(np.array, (groups[0], groups[-1]))
        checks = variance_check(w, mass, a, b)
        assert abs(checks["cv2"] - 1 / 3 - 1 / (6 * d * d)) < 1e-11
        nu, loc, op, sink, mean = phase_law(w, mass, a, b)

        for s1 in (0.05 / mean, 0.75 / mean, 4 / mean):
            g1, g2 = [
                nu @ np.linalg.solve(op + x * np.eye(len(op)), sink)[loc]
                for x in (s1, 4 * s1)
            ]
            assert abs(g2 - lower_second(g1, 4, d)) < 1e-12
        equality.append(dict(edges=d, **checks))
    maxima = {
        k: max(r[k] for r in rows)
        for k in ("second_moment_error", "cut_error", "invariant_error", "mean_error")
    }
    assert max(maxima.values()) < 3e-8
    report = {
        "random_checks": len(rows),
        "errors": maxima,
        "sharp": equality,
        "reset": exact_reset(),
    }
    (RUN / "variance-proof.json").write_text(
        json.dumps(report, indent=2, allow_nan=False) + "\n"
    )
    print(maxima, report["reset"])


if __name__ == "__main__":
    main()
