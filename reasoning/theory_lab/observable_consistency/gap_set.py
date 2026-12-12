"""Sweep the signs of all four-row minors for interval-valued two-mode band ratios.

Rounded input endpoints are treated as exact binary rationals. A root bracket
is proved with integer arithmetic in q=exp(-gap*tick). Report open-cell and
at-event feasibility separately. Repeated event functions are grouped exactly.
"""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json
import math
from collections import defaultdict
from fractions import Fraction
from itertools import combinations, pairwise

import numpy as np
from theory_lab.observable_consistency.gates import OUT, RESEARCH, error_interval, read_epr
from scipy.optimize import linprog

INITIAL_BITS = 44


def root_box(a, b, c, target, den):
    # Monotone C(q); factors below clear all denominators of C(q) - target.
    low, high = 0, den
    left_denom = den ** (a + b)
    right_denom = den ** (b + c)
    mid_factor = den**b
    x_denom, y_denom = den**a, den**c
    while high - low > 1:
        p = (low + high) // 2
        pivot = target.denominator * (left_denom - p ** (a + b)) * (
            right_denom - p ** (b + c)
        ) - target.numerator * p**b * mid_factor * (x_denom - p**a) * (y_denom - p**c)
        if pivot == 0:
            return p, p
        if pivot > 0:
            low = p
        else:
            high = p
    return low, high


def sign(x):
    return (x > 0) - (x < 0)


def polynomial(key):
    a, b, c, target = key
    coeff = [0] * (a + 2 * b + c + 1)
    for i, j in [(0, 1), (a + b, -1), (b + c, -1), (a + 2 * b + c, 1)]:
        coeff[i] += j * target.denominator
    for i, j in [(b, -1), (a + b, 1), (b + c, 1), (a + b + c, -1)]:
        coeff[i] += j * target.numerator
    return coeff


def primitive(coeff):
    while coeff and coeff[-1] == 0:
        coeff.pop()
    if not coeff:
        return []
    divisor = math.gcd(*coeff)
    return [v // divisor for v in coeff]


def common_root(first, second, box, den):
    # GCD over the rationals by primitive integer pseudo-remainders.
    f, g = polynomial(first), polynomial(second)
    while g:
        while len(f) >= len(g):
            lead = f[-1]
            shift = len(f) - len(g)
            f = [g[-1] * v for v in f]
            for i, v in enumerate(g):
                f[shift + i] -= lead * v
            f = primitive(f)
        f, g = g, f
    # All event polynomials contain (1-q)^2; its endpoint is outside the domain.
    while len(f) > 1 and sum(f) == 0:
        rev = [f[-1]]
        for v in f[-2:0:-1]:
            rev.append(v + rev[-1])
        f = list(reversed(rev))
    while len(f) > 1 and f[0] == 0:
        f = f[1:]

    def evaluate(numerator):
        value = f[-1]
        power = 1
        for v in f[-2::-1]:
            power *= den
            value = numerator * value + v * power
        return sign(value)

    return evaluate(box[0]) * evaluate(box[1]) <= 0


def event_data(ticks, lower, upper):
    r = list(map(Fraction.from_float, np.column_stack([lower, upper]).ravel()))
    t = np.repeat(ticks, 2).tolist()
    sets = list(combinations(range(len(t)), 4))
    initial = []
    by_key = defaultdict(list)
    for idx, (i, j, k, l) in enumerate(sets):
        A = (r[k] - r[i]) * (r[l] - r[j])
        B = (r[j] - r[i]) * (r[l] - r[k])
        a, b, c = t[j] - t[i], t[k] - t[j], t[l] - t[k]
        orient = (-1) ** ((i % 2) + (j % 2) + (k % 2) + (l % 2))
        if a == 0 or c == 0:
            val = -B
        elif b == 0:
            val = A - B
        else:
            val = -B if B else A
            if B and A / B > Fraction((a + b) * (b + c), a * c):
                by_key[min(a, c), b, max(a, c), A / B].append(idx)
        initial.append(orient * sign(val))
    bits = INITIAL_BITS
    while bits <= 4096:
        den = 1 << bits
        groups = defaultdict(list)
        equations = {}
        for key, indices in by_key.items():
            box = root_box(*key, den)
            if (
                box in groups
                and box[0] != box[1]
                and not common_root(equations[box], key, box, den)
            ):
                break
            groups[box].extend(indices)
            equations[box] = key
        else:
            ordered = sorted(groups)
            assert all(left[1] <= right[0] for left, right in pairwise(ordered))
            return (
                np.array(sets),
                np.array(initial, dtype=np.int8),
                groups,
                equations,
                den,
            )
        bits *= 2
    raise ArithmeticError("event order unresolved at precision limit")


def independent_lp(ticks, lower, upper, q):
    z = q**ticks
    u = (z - z[0]) / (z[-1] - z[0])
    design = np.column_stack([1 - u, u])
    pad = np.zeros(len(z))
    a = np.vstack(
        [
            np.column_stack([design, -upper[:, None] * design, pad]),
            np.column_stack([-design, lower[:, None] * design, pad]),
            [0, 0, -1, 0, 1],
            [0, 0, 0, -1, 1],
        ]
    )
    fit = linprog(
        [0, 0, 0, 0, -1],
        A_ub=a,
        b_ub=np.zeros(len(a)),
        A_eq=[[0, 0, 1, 1, 0]],
        b_eq=[2],
        bounds=[(None, None)] * 2 + [(0, None)] * 3,
    )
    return bool(fit.success and fit.x[-1] > 1e-7)


def solve(ticks, lower, upper, tick_size):
    assert len(ticks) >= 2 and np.all(np.diff(ticks) > 0) and np.all(upper > lower)
    ticks = np.asarray(ticks, dtype=int) - int(ticks[0])
    n = 2 * len(ticks)
    sets, signs, groups, equations, den = event_data(ticks, lower, upper)
    triples = {v: i for i, v in enumerate(combinations(range(n), 3))}
    tids = np.array(
        [[triples[tuple(np.delete(row, j))] for j in range(4)] for row in sets]
    )
    direction = np.array([-1, 1, -1, 1])
    table = np.zeros((len(triples), n), dtype=np.int8)
    table[tids, sets] = signs[:, None] * direction

    def supported(rows):
        vectors = table[rows]
        ray = (vectors.min(1) >= 0) | (vectors.max(1) <= 0)
        # Any nonzero row product at the first or last gate implies positive D
        # there, after orienting the feasible ray; sum two rays if necessary.
        return np.array(
            [
                np.count_nonzero(ray & np.any(vectors[:, :2], axis=1)),
                np.count_nonzero(ray & np.any(vectors[:, -2:], axis=1)),
            ]
        )

    counts = supported(slice(None))
    start = bool(min(counts) > 0)
    current = start
    changes = []
    for box, indices in sorted(groups.items()):
        rows = tids[indices]
        cols = sets[indices]
        touched = np.unique(rows)
        previous = supported(touched)
        table[rows, cols] = 0
        rest = counts - previous
        at = bool(min(rest + supported(touched)) > 0)
        table[rows, cols] = -signs[indices, None] * direction
        counts = rest + supported(touched)
        following = bool(min(counts) > 0)
        if current != at or at != following:
            a, b, c, cr = equations[box]
            changes.append(
                {
                    "q_numerators": box,
                    "before": current,
                    "at": at,
                    "after": following,
                    "gap_interval": [
                        -math.log(box[1] / den) / tick_size,
                        -math.log(box[0] / den) / tick_size if box[0] else None,
                    ],
                    "equation_ticks": [a, b, c],
                    "target_cross": str(cr),
                }
            )
        current = following

    lp_checks = 0
    for duration in [0.1, 0.5, 1.0, 2.0, 4.0, 8.0, 12.0]:
        q = math.exp(-duration / np.ptp(ticks))
        status = start
        for event in changes:
            low, high = event["q_numerators"]
            assert not low <= q * den <= high
            if q * den > high:
                status = event["after"]
        assert status == independent_lp(ticks, lower, upper, q), (duration, status)
        lp_checks += 1
    return {
        "ticks": ticks.tolist(),
        "tick_size": tick_size,
        "intervals": [lower.tolist(), upper.tolist()],
        "exact_dyadic_denominator": den,
        "quartic_minors": len(sets),
        "distinct_events": len(groups),
        "near_infinite_gap": start,
        "near_zero_gap": current,
        "changes": changes,
        "lp_checks": lp_checks,
    }


def main():
    cases = {}
    for label, s, select, subset in [
        ("seven", 1.0, slice(None, None, 2), "all"),
        ("thirteen", 1.0, slice(None), "all"),
        ("thirteen", 1.30, slice(None), "all"),
        ("thirteen", 1.5, slice(None), "all"),
        ("odd", 1.0, slice(None), 1),
    ]:
        t, a, b, ea, eb = read_epr("4CzIPN", subset)
        lower, upper = error_interval(a[select], b[select], ea, eb, s)
        ns = np.rint(t[select] * 1000).astype(int)
        step = int(np.gcd.reduce(np.diff(ns)))
        cases[f"4CzIPN/{label}/{s}"] = solve(
            (ns - ns[0]) // step, lower, upper, step / 1000
        )
    ta = json.loads((RESEARCH / "triplet-ta-spectra/bands.json").read_text())
    group = ta["DCM300"]["groups"]["10-20-50-100-200-500-1000"]
    t = np.array([10, 20, 50, 100, 200, 500, 1000])

    def values(k, col):
        return np.array([group[k]["values"][str(ti)][col] for ti in t])

    for s in [0.10, 0.20, 1.0]:
        lower, upper = error_interval(
            values("730", "mOD"),
            values("660", "mOD"),
            values("730", "error_mOD"),
            values("660", "error_mOD"),
            s,
        )
        cases[f"TMCz-BO/DCM300/730/{s}"] = solve((t - t[0]) // 10, lower, upper, 10.0)
    t = np.arange(5)
    sig = 1 / (1 + 4 * 2.0 ** (-t))
    cases["known_log2"] = solve(t, sig - 0.0001, sig + 0.0001, 1.0)
    for factor in [2, 3]:
        exact = factor ** t.astype(float)
        width = 0.125 * (-1) ** t
        lo = np.minimum(exact, exact + width)
        hi = np.maximum(exact, exact + width)
        bound = solve(t, lo, hi, 1.0)
        (only,) = bound["changes"]
        assert not only["before"] and only["at"] and not only["after"]
        assert abs(only["gap_interval"][0] - np.log(factor)) < 1e-10
        cases[f"singleton_log{factor}"] = bound
    (OUT / "gap-set.json").write_text(
        json.dumps(cases, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    main()
