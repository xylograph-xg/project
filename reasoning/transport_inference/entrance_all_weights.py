"""Decide all positive frequency pairs on a specified rational network."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json

import sympy as sy

from .entrance_cycles import GRAPHS, RUN
from .entrance_proof import set_transform


def network_legs(graph, conductance, mass, killing, s):
    n, a, b, edges = graph
    w = sy.zeros(n)
    for (i, j), c in zip(edges, conductance, strict=True):
        w[i, j] = w[j, i] = c
    lap = sy.diag(*list(w * sy.ones(n, 1))) - w
    interior = [i for i in range(n) if i not in a + b]
    h = sy.zeros(n, 1)
    for j in b:
        h[j] = 1
    if interior:
        solution = (
            lap.extract(interior, interior).inv()
            * w.extract(interior, b)
            * sy.ones(len(b), 1)
        )
        for j, value in zip(interior, solution, strict=True):
            h[j] = value
    flux = (w * h).extract(a, [0])
    nu = flux.T / sum(flux)
    lap += sy.diag(*[mi * ki for mi, ki in zip(mass, killing, strict=True)])
    return (
        nu,
        set_transform(lap, mass, a, b, s),
        set_transform(lap, mass, b, a, s),
    )


def law_for(graph, conductance, mass, killing, s):
    nu, forward, back = network_legs(graph, conductance, mass, killing, s)
    return sy.factor((nu * forward * back * sy.ones(nu.cols, 1))[0])


def all_frequencies(g, s, n, *, max_refinements=128):
    y = sy.Symbol("y")
    p, d = sy.fraction(sy.cancel(g))
    if p.subs(s, 1) < 0:
        p, d = -p, -d
    cheb = sy.chebyshevt(n, y)
    equation = sy.Poly(p * cheb**2 - d, y, s)
    slope = sy.Poly(
        2 * p * d * (y - 1) * cheb.diff(y) + s * (p.diff(s) * d - p * d.diff(s)) * cheb,
        y,
        s,
    )
    # Pick the irreducible factor carrying the smooth branch Y>1. It has a unique
    # simple positive-domain root for every s>0 since T_n is increasing there.
    root_factor = next(
        f
        for f, _ in equation.factor_list()[1]
        if sy.Poly(f.as_expr().subs(s, 1), y).count_roots(1, sy.oo) == 1
    )
    res = sy.resultant(root_factor.as_expr(), slope.as_expr(), y)
    if res == 0:
        return {"compatible": True, "identically_sharp": True}
    # A negative value is an open condition, so one rational sample between
    # any two consecutive critical s values suffices. Refine away touching brackets.
    critical = sy.Poly(res, s).sqf_part()
    if critical.eval(0) == 0:
        critical = critical.exquo(sy.Poly(s, s))
    precision = sy.Rational(1, 8)
    for _ in range(max_refinements):
        intervals = [pair for pair, _ in critical.intervals(eps=precision, inf=0)]
        previous = [0] + [hi for _, hi in intervals]
        if all(lo > before for (lo, _), before in zip(intervals, previous)):
            break
        precision /= 4
    else:
        raise ArithmeticError("critical intervals unresolved")
    samples = [(previous[i] + lo) / 2 for i, (lo, _) in enumerate(intervals)] + [
        previous[-1] + 1
    ]
    decisions = []
    for point in samples:
        eq = sy.Poly(equation.as_expr().subs(s, point), y)
        condition = sy.Poly(slope.as_expr().subs(s, point), y)
        precision = sy.Rational(1, 16)
        for _ in range(max_refinements):
            (low, high), _ = eq.intervals(eps=precision, inf=1)[0]
            if low == high or condition.count_roots(low, high) == 0:
                break
            precision /= 4
        else:
            raise ArithmeticError("slope sign unresolved")
        sign = sy.sign(condition.eval((low + high) / 2))
        assert sign in (1, -1)
        decisions.append({"s": str(point), "sign": int(sign)})
    return {
        "compatible": all(row["sign"] > 0 for row in decisions),
        "critical_degree": critical.degree(),
        "positive_critical_intervals": [[str(x), str(y1)] for x, y1 in intervals],
        "samples": decisions,
    }


def main():
    s = sy.Symbol("s")
    route = (4, [0, 1], [2, 3], [(0, 2), (1, 3), (2, 3)])
    cases = [
        ("sharp_edge", (2, [0], [1], [(0, 1)]), [1], [1, 1], [0, 0], (1,)),
        ("below_threshold", route, [1, 1, 1], [1, 3, 2, 1], [0] * 4, (1, 3)),
        ("above_threshold", route, [1, 1, 3], [1, 3, 2, 1], [0] * 4, (1, 2, 3)),
    ]
    for name in ("pendant", "parallel", "bridge", "unequal", "buried"):
        graph = GRAPHS[name]
        n = graph[0]
        cases.append(
            (
                name,
                graph,
                list(range(1, len(graph[-1]) + 1)),
                [i % 3 + 1 for i in range(n)],
                [int(name == "bridge" and i == 2) for i in range(n)],
                (n - 1,),
            )
        )
    rows = []
    for name, graph, c, m, k, counts in cases:
        g = law_for(graph, c, m, k, s)
        for n in counts:
            verdict = all_frequencies(g, s, n)
            assert verdict["compatible"] == (name != "above_threshold" or n != 1)
            if name == "sharp_edge":
                assert verdict["identically_sharp"]
            rows.append(
                {
                    "case": name,
                    "n": n,
                    "c": c,
                    "mass": m,
                    "killing": k,
                    "G": str(g),
                    **verdict,
                }
            )
            print(name, n, verdict["compatible"], flush=True)
    (RUN / "all-weights.json").write_text(json.dumps(rows, indent=2) + "\n")


if __name__ == "__main__":
    main()
