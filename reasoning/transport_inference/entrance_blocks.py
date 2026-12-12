"""Recover the long-block Laplace root from short, consecutive round trips."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json

import sympy as sy

from .entrance_all_weights import network_legs
from .entrance_cycles import GRAPHS, RUN


def shifted_recurrence(moments):
    """Input g_1,...,g_2r. No zero-frequency coefficient is required."""
    r = len(moments) // 2
    hankel = sy.Matrix(r, r, lambda i, j: moments[i + j])
    order = hankel.rank()
    coefficients = hankel[:order, :order].inv() * sy.Matrix(moments[order : 2 * order])
    x = sy.Symbol("x")
    return sy.Poly(x**order - sum(c * x**k for k, c in enumerate(coefficients)), x)


def block_check(graph, conductances, mass, killing, s):
    nu, forward, back = network_legs(graph, conductances, mass, killing, s)
    kernel = forward * back
    r = min(forward.shape)
    row = nu
    moments = []
    for _ in range(2 * r):
        row = row * kernel
        moments.append(sum(row))
    poly = shifted_recurrence(moments)
    characteristic = kernel.charpoly(poly.gens[0]).as_poly()
    assert characteristic.rem(poly).is_zero
    recovered = poly.real_roots()[-1]
    direct = characteristic.real_roots()[-1]
    assert recovered == direct
    return {
        "s": str(s),
        "rank_bound": r,
        "moments": [str(x) for x in moments],
        "order": poly.degree(),
        "polynomial": str(poly.as_expr()),
        "root": float(direct),
    }


def single_gate():
    s = sy.Symbol("s")
    graph = (4, [0, 3], [1], [(0, 1), (1, 2), (2, 3)])
    nu, forward, back = network_legs(graph, [1, 2, 3], [1, 2, 3, 4], [0] * 4, s)
    kernel = forward * back
    one = sy.ones(2, 1)
    first_a = sy.factor((nu * kernel * one)[0])
    first_b = sy.factor((back * forward)[0])
    two = sy.factor((nu * kernel**2 * one)[0])
    assert first_a != first_b and sy.cancel(two / first_a - first_b) == 0
    # Two unequal weights give the covariance directly without differencing variances.
    t = sy.Symbol("t")
    joint = (nu * kernel * kernel.subs(s, t) * one)[0]
    mean = -first_a.diff(s).subs(s, 0)
    cov = sy.factor(joint.diff(s, t).subs({t: 0, s: 0}) - mean**2)
    assert (first_b - first_a).diff(s, 2).subs(s, 0) == 2 * cov
    return {
        "A": graph[1],
        "B": graph[2],
        "edges": graph[3],
        "conductances": [1, 2, 3],
        "mass": [1, 2, 3, 4],
        "entrance": [str(x) for x in nu],
        "G_A": str(first_a),
        "G_B": str(first_b),
        "mean": str(mean),
        "lag_one_cov": str(cov),
    }


def rare_entry():
    graph = (4, [0, 1], [2, 3], [(0, 2), (1, 3), (0, 1)])
    rows = []
    for exponent in (2, 4, 6, 8):
        eta = sy.Rational(1, 10**exponent)
        nu, f, b = network_legs(
            graph,
            [1 - eta, eta, eta**2],
            [1 - eta, eta / 9, 1 - eta, eta / 9],
            [0] * 4,
            sy.Integer(1),
        )
        kernel = f * b
        assert nu == sy.Matrix([[1 - eta, eta]])
        eigenvalues = kernel.charpoly().as_poly().real_roots()
        low, high = map(float, eigenvalues)
        first = sum(nu * kernel)
        fast_weight = float(
            (first - eigenvalues[0]) / (eigenvalues[1] - eigenvalues[0])
        )
        row = nu
        errors = []
        for step in range(1, 9):
            row = row * kernel
            errors.append(abs(sum(row) - sy.Rational(1, 4) ** step))
        crossover = 1
        while fast_weight * high**crossover < (1 - fast_weight) * low**crossover:
            crossover += 1
        rows.append(
            {
                "fast_entrance_probability": str(eta),
                "root": high,
                "fast_spectral_weight": fast_weight,
                "max_error_first_eight": float(max(errors)),
                "first_dominant_fast_term": crossover,
            }
        )
    assert rows[-1]["max_error_first_eight"] < 1e-8 and rows[-1]["root"] > 0.80999
    return rows


def main():
    rows = {}
    for name in ("parallel", "bridge", "buried"):
        graph = GRAPHS[name]
        n, _a, _b, edges = graph
        rows[name] = [
            block_check(
                graph,
                list(range(1, len(edges) + 1)),
                [j % 3 + 1 for j in range(n)],
                [int(name == "bridge" and j == 2) for j in range(n)],
                s,
            )
            for s in [sy.Rational(1, 5), sy.Rational(4, 5), sy.Integer(10)]
        ]
    # A repeated geometric sequence produces a rank-deficient Hankel matrix.
    assert (
        shifted_recurrence([sy.Rational(1, 2) ** k for k in range(1, 7)]).degree() == 1
    )
    report = {
        "single_gate": single_gate(),
        "short_blocks": rows,
        "rare_entry": rare_entry(),
    }
    (RUN / "short-blocks.json").write_text(json.dumps(report, indent=2) + "\n")
    print(report["single_gate"])


if __name__ == "__main__":
    main()
