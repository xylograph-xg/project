"""Positive-polynomial certificate for all conductances and masses of a four-state path."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json
from collections import Counter
from itertools import accumulate, permutations

import sympy as sy
from sympy import ZZ
from sympy.polys.rings import ring

from .entrance_cycles import RUN


def frequency_classification():
    s, k = sy.symbols("s k", positive=True)
    base = 1 + 2 * k
    law = ((1 + 3 * s) * (base + s) + (1 + s) * (base + 2 * s)) / (
        2 * (1 + s) * (1 + 3 * s) * (base + 3 * (1 + k) * s + 2 * s * s)
    )
    elasticity = sy.factor(-s * law.diff(s) / law)

    def numerator(expr):
        n, d = sy.fraction(sy.factor(expr))
        assert min(sy.Poly(d, s, k).coeffs()) > 0
        return n

    # Sufficient condition for n=2, printed in the derivation.
    lhs = 5 - 3 * law - 2 * elasticity
    checks = [
        sy.Poly(numerator(e), s, k)
        for e in (lhs, lhs**2 - 4 * (1 + elasticity) ** 2 * law)
    ]
    minima = [int(min(p.coeffs())) for p in checks]
    assert min(minima) > 0
    cutoff = (43 - 10 * sy.sqrt(15)) / 3
    one = 2 - elasticity
    inequalities = []
    for expr in (one, one**2 - 4 * law):
        coeffs = sy.Poly(numerator(expr), s).terms()
        for (power,), value in coeffs:
            if sy.expand(value) == 9 * k**2 - 258 * k + 349:
                assert sy.simplify(value.subs(k, cutoff)) == 0 and cutoff < sy.Rational(
                    3, 2
                )
                continue
            # Substitute k=(3/2)u/(1+u) to certify positivity over [0,3/2].
            u = sy.Symbol("u", nonnegative=True)
            res = sy.Poly(
                sy.cancel(
                    value.subs(k, 3 * u / (2 + 2 * u)) * (1 + u) ** sy.degree(value, k)
                ),
                u,
            )
            assert min(res.coeffs()) > 0
        inequalities.append({p[0]: str(sy.factor(c)) for p, c in coeffs})
    alpha = sy.limit(s * s * law, s, sy.oo)
    beta = sy.limit(s * (s * s * law - alpha), s, sy.oo)
    intercept = -beta / (2 * alpha ** sy.Rational(3, 2))
    assert sy.simplify(intercept.subs(k, cutoff) - 1) == 0 and intercept.diff(k) < 0
    return {
        "n2_positive_minima": minima,
        "n1_polynomials": inequalities,
        "alpha": str(alpha),
        "beta": str(beta),
        "cutoff": str(cutoff),
        "cutoff_numeric": float(cutoff),
    }


def path_law(shift, b, base, k, times):
    x, y, z, t = times
    # Holding parameters at both ends are divided by their local crossing conductance.
    det = base + shift * ((1 + k) * b * t + (b + k) * z) + shift**2 * b * z * t
    den = (1 + b) * (1 + shift * x) * (1 + shift * y) * det
    num = (1 + shift * y) * (base + shift * b * t) + b * (1 + shift * x) * (
        base + shift * b * z
    )
    return num, den


def main():
    # Normalize one crossing conductance to 1. Exchange the two arms so b>=1.
    _, h, k, a, e, f, g = ring("h,k,a,e,f,g", ZZ)
    b = 1 + h
    base = b + k * (1 + b)
    levels = list(accumulate([a, e, f, g]))
    checks = []
    for order in permutations(range(4)):
        x, y, z, t = [levels[i] for i in order]

        n1, d1 = path_law(1, b, base, k, (x, y, z, t))
        n4, d4 = path_law(4, b, base, k, (x, y, z, t))
        poly = n4 * (2 * d1 - n1) ** 2 - d4 * n1**2
        negative = Counter(sum(m[2:]) for m, v in poly.items() if v < 0)
        # For the homogeneous quadratic part use CV^2>=1/2, hence coefficient
        # >= D(0)^3 * E[T]^2. This removes artificial negative cross terms.
        quadratic = (1 + b) * base**3 * (x + b * y + z + b * t) ** 2
        coeff = {m: 2 * int(v) for m, v in poly.items() if sum(m[2:]) != 2}
        coeff.update({m: 2 * int(v) for m, v in quadratic.items()})
        squares = []
        for m in sorted(key for key, value in coeff.items() if value < 0):
            needed = -coeff[m] // 2
            choices = []
            for lo, amount in coeff.items():
                if amount <= 0 or lo >= m:
                    continue
                hi = tuple(2 * u - v for u, v in zip(m, lo))
                available = min(amount, coeff.get(hi, 0))
                if available > 0:
                    choices.append((available, lo, hi))
            for available, lo, hi in sorted(choices, reverse=True):
                used = min(needed, available)
                if used <= 0:
                    break
                coeff[lo] -= used
                coeff[hi] -= used
                coeff[m] += 2 * used
                squares.append({"center": m, "low": lo, "high": hi, "weight": used})
                needed -= used
            assert needed == 0, (order, m, needed)
        assert min(coeff.values()) >= 0
        checks.append(
            {
                "order": order,
                "monomials": len(poly),
                "negative_degrees": negative,
                "squares": squares,
                "positive_remainder": sum(v > 0 for v in coeff.values()),
            }
        )
    (RUN / "path-certificate.json").write_text(
        json.dumps(
            {"orders": checks, "one_parameter": frequency_classification()}, indent=2
        )
        + "\n"
    )
    print("orders", len(checks), "squares", sum(len(x["squares"]) for x in checks))


if __name__ == "__main__":
    main()
