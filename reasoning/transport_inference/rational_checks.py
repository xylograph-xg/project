"""Exact, independent hitting-time derivatives on small reversible generators."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json

import sympy as sp

from . import OUT


def evaluate(weights, mass):
    n = len(mass)
    lap = sp.diag(*(sum(row) for row in weights)) - sp.Matrix(weights)
    h = sp.zeros(n, 1)
    h[-1] = 1
    interior = list(range(1, n - 1))
    inv = lap[interior, interior].inv()
    h[1 : n - 1, :] = -inv * lap[interior, [n - 1]]
    resistance = 1 / (lap * h)[n - 1]
    optimum = sp.Matrix(
        [
            resistance * sum(weights[i][j] * (h[i] - h[j]) ** 2 for j in range(n)) / 2
            for i in range(n)
        ]
    )
    weights_mass = sp.Matrix(mass)
    delta = weights_mass / sum(mass) - optimum
    best = (
        sp.Rational(1, 3)
        + resistance
        * sum(weights[i][j] * (h[i] - h[j]) ** 4 for i in range(n) for j in range(i))
        / 6
    )
    expected = (
        best
        + 2 * delta.dot(h) ** 2
        + 2 * (delta[interior, :].T * inv * delta[interior, :])[0] / resistance
    )
    s = sp.symbols("s", positive=True)
    op = lap + s * sp.diag(*mass)
    targets = []
    for i, j in [(0, n - 1), (n - 1, 0)]:
        left = [q for q in range(n) if q != j]
        sol = op[left, left].inv() * (-lap[left, [j]])
        targets.append(sol[left.index(i)])
    gamma = sp.factor(sp.prod(targets))
    mean = -gamma.diff(s).subs(s, 0)
    variance = gamma.diff(s, 2).subs(s, 0) - mean**2
    assert sp.simplify(variance / mean**2 - expected) == 0
    assert mean == resistance * sum(mass)
    return (
        dict(
            mean=str(mean),
            cv2=str(sp.cancel(variance / mean**2)),
            optimum=list(map(str, optimum)),
            best=str(best),
            gamma=str(gamma),
        ),
        gamma,
        s,
    )


def main():
    chain = [[0, 1, 0, 0], [1, 0, 1, 0], [0, 1, 0, 1], [0, 0, 1, 0]]
    path, g, s = evaluate(chain, [1, 2, 2, 1])
    n = 3
    sharp = 1 / sp.chebyshevt(n, 1 + s * sp.Rational(path["mean"]) / (2 * n * n)) ** 2
    assert sp.cancel(g - sharp) == 0
    network = [
        [0, 2, 3, 0, 0],
        [2, 0, 1, 4, 0],
        [3, 1, 0, 2, 1],
        [0, 4, 2, 0, 2],
        [0, 0, 1, 2, 0],
    ]
    generic, g, s = evaluate(network, [2, 5, 1, 4, 3])
    lower4 = (g / (2 - g)) ** 2
    reduced = sp.factor(g.subs(s, 4 * s) - lower4)
    numerator, denominator = map(sp.Poly, sp.fraction(reduced))
    assert all(v >= 0 for v in numerator.all_coeffs()) and all(
        v >= 0 for v in denominator.all_coeffs()
    )
    result = dict(
        sharp=path,
        generic=generic,
        gap_numerator_coefficients=list(map(str, numerator.all_coeffs())),
        gap_denominator_coefficients=list(map(str, denominator.all_coeffs())),
    )
    (OUT / "rational-checks.json").write_text(json.dumps(result, indent=2) + "\n")
    print(
        "sharp",
        path["cv2"],
        "generic",
        generic["cv2"],
        "positive gap for every positive rational or real s",
    )


if __name__ == "__main__":
    main()
