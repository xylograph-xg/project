"""Exact mass optimization for stationary first entrances on fixed small networks."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json
from itertools import combinations

import sympy as sy

from .entrance_cycles import GRAPHS, RUN
from .entrance_proof import set_transform


def occupation_graph(graph, conductances):
    n, a, b, edges = graph
    w = sy.zeros(n)
    for (i, j), c in zip(edges, conductances, strict=True):
        w[i, j] = w[j, i] = c
    lap = sy.diag(*list(w * sy.ones(n, 1))) - w
    interior = [i for i in range(n) if i not in a + b]
    h = sy.zeros(n, 1)
    for i in b:
        h[i] = 1
    if interior:
        potential = (
            lap.extract(interior, interior).inv()
            * w.extract(interior, b)
            * sy.ones(len(b), 1)
        )
        for i, value in zip(interior, potential, strict=True):
            h[i] = value
    flux = (w * h).extract(a, [0])
    cap = sum(flux)
    nu = flux.T / cap
    first = [i for i in range(n) if i not in b]
    second = [i for i in range(n) if i not in a]
    phase_nodes = first + second
    op = sy.diag(lap.extract(first, first), lap.extract(second, second))
    for j in b:
        for i, node in enumerate(first):
            op[i, len(first) + second.index(j)] = -w[node, j]
    rewards = sy.eye(n).extract(phase_nodes, range(n))
    initial = sy.zeros(1, len(phase_nodes))
    for i, p in zip(a, nu, strict=True):
        initial[first.index(i)] = p
    fundamental = op.inv()
    occupation = initial * fundamental
    mean = occupation * rewards
    assert mean == sy.ones(1, n) / cap
    ordered = rewards.T * sy.diag(*list(occupation)) * fundamental * rewards
    covariance = (ordered + ordered.T - mean.T * mean) * cap**2
    energy = sy.Matrix(
        [
            sum(w[i, j] * (h[i] - h[j]) ** 2 for j in range(n)) / (2 * cap)
            for i in range(n)
        ]
    )
    return covariance, energy, lap, nu


def optimal_masses(covariance):
    n = covariance.rows
    for count in range(n, 0, -1):
        for active in combinations(range(n), count):
            u = covariance.extract(active, active).inv() * sy.ones(count, 1)
            m = sy.zeros(n, 1)
            for i, val in zip(active, u / sum(u), strict=True):
                m[i] = val
            grad = covariance * m
            if min(m) >= 0 and min(grad) == grad[active[0]]:
                return m
    raise ValueError("no simplex KKT point")


def main():
    rows = []
    s = sy.Symbol("s")
    hand = (4, [0, 3], [1], [(0, 1), (1, 2), (2, 3)])
    for name, graph in {"unit_path": hand, **GRAPHS}.items():
        n, a, b, edges = graph
        conductances = (
            [1] * len(edges) if name == "unit_path" else list(range(1, len(edges) + 1))
        )
        cov, energy, lap, nu = occupation_graph(graph, conductances)
        optimum = optimal_masses(cov)

        # Zero optimal masses can only be approached. Check a strictly positive
        # nearby mass by a separately built product of first-hit transforms.
        m = (optimum + sy.ones(n, 1) / n) / 2
        law = (
            nu
            * set_transform(lap, m, a, b, s)
            * set_transform(lap, m, b, a, s)
            * sy.ones(len(a), 1)
        )[0]
        exact = law.diff(s, 2).subs(s, 0) / law.diff(s).subs(s, 0) ** 2 - 1
        optimal_cv = (optimum.T * cov * optimum)[0]
        energy_cv = (energy.T * cov * energy)[0]
        assert (m.T * cov * m)[0] == exact and optimal_cv <= energy_cv
        rows.append(
            {
                "graph": name,
                "edges": edges,
                "conductances": conductances,
                "A": a,
                "B": b,
                "energy_mass": [str(x) for x in energy],
                "optimal_mass": [str(x) for x in optimum],
                "cv2_energy": str(energy_cv),
                "cv2_opt": str(optimal_cv),
                "independent_cv2": str(exact),
            }
        )
    assert any(r["cv2_energy"] != r["cv2_opt"] for r in rows)
    (RUN / "optimal-masses.json").write_text(json.dumps(rows, indent=2) + "\n")
    print([(r["graph"], r["cv2_opt"], r["cv2_energy"]) for r in rows])


if __name__ == "__main__":
    main()
