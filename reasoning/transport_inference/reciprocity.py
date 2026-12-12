"""Sharp off-diagonal reciprocity bound with unknown port gains and bounded profile mismatch."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


from itertools import combinations, permutations
import json
import numpy as np
from scipy.optimize import linprog

from . import OUT


def solve_ports(y):
    n = len(y)
    edges = [
        (i, j) for i, j in combinations(range(n), 2) if y[i, j] > 0 and y[j, i] > 0
    ]
    z = np.array([np.log(y[i, j] / y[j, i]) for i, j in edges])
    incidence = np.zeros((len(edges), n))
    for k, (i, j) in enumerate(edges):
        incidence[k, i], incidence[k, j] = 1.0, -1.0
    opt = linprog(
        np.r_[np.zeros(n), 1.0],
        A_ub=np.c_[np.r_[incidence, -incidence], -np.ones(len(edges) * 2)],
        b_ub=np.r_[z, -z],
        bounds=[(0.0, 0.0)] + [(None, None)] * (n - 1) + [(0, None)],
        method="highs",
    )
    assert opt.success
    return edges, opt.x[:-1], z - incidence @ opt.x[:-1], opt.fun


def max_cycle(y):
    largest = 0.0
    for k in range(3, len(y) + 1):
        for ring in combinations(range(len(y)), k):
            for perm in permutations(ring[1:]):
                a = np.array((ring[0],) + perm)
                b = np.roll(a, -1)
                if np.min(y[a, b]) > 0 and np.min(y[b, a]) > 0:
                    largest = max(largest, abs(np.log(y[a, b] / y[b, a]).mean()))
    return largest


def passive_witness(y):
    edges, u, e, delta = solve_ports(y)
    # Two private connected states per observed pair. Inverse of [[2,-1],[-1,2]].
    green = np.kron(np.eye(len(edges)), np.array([[2.0, 1.0], [1.0, 2.0]]) / 3)
    c = np.zeros((len(y), 2 * len(edges)))
    p = c.copy()
    for k, (i, j) in enumerate(edges):
        ei, ej = e[k] / 2, -e[k] / 2
        ci = np.sqrt(3 * y[i, j] * np.exp(-u[i] - ei))
        c[i, 2 * k] = c[j, 2 * k + 1] = ci
        p[i, 2 * k] = ci * np.exp(u[i] + ei)
        p[j, 2 * k + 1] = ci * np.exp(u[j] + ej)
    pred = p @ green @ c.T
    error = max(
        abs(pred[i, j] / y[i, j] - 1) for i, j in edges + [(j, i) for i, j in edges]
    )
    assert error < 5e-10
    return np.exp(delta), error


def example():
    rng = np.random.default_rng(120122)
    rows = []
    for n in (3, 4, 6):
        y = rng.lognormal(0.0, 1.2, (n, n))
        gain = y * rng.lognormal(0.0, 1.0, (n, 1)) * rng.lognormal(0.0, 1.0, n)
        ratio, forward = passive_witness(y)
        np.testing.assert_allclose(np.log(ratio), max_cycle(y), atol=2e-10)
        np.testing.assert_allclose(np.log(ratio), solve_ports(gain)[-1], atol=2e-10)
        rows.append(
            dict(ports=n, required_dynamic_range=ratio, forward_relative_error=forward)
        )
    # All triangles pass an edge halfwidth of one, yet the four-cycle fails.
    logs = np.zeros((4, 4))
    for i in range(4):
        j = (i + 1) % 4
        logs[i, j] = 1.4
        logs[j, i] = -1.4
    y = np.exp(logs / 2)
    triangles = max(max_cycle(y[np.ix_(t, t)]) for t in combinations(range(4), 3))
    rows.append(dict(four_cycle=max_cycle(y), max_triangle=triangles))
    return rows


if __name__ == "__main__":
    data = example()
    (OUT / "reciprocity-checks.json").write_text(json.dumps(data, indent=2) + "\n")
    print(data)
