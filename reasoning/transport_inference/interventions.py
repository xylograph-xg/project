"""Infer normalized principal minors of a Green function from one scalar readout."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


from itertools import combinations
import json
import numpy as np

from . import OUT


def operator(rates, killing):
    return np.diag(rates.sum(axis=1) + killing) - rates


def subsets(sites):
    return [
        indices for k in range(1, len(sites) + 1) for indices in combinations(sites, k)
    ]


def settings(n):
    zero = np.zeros(n, dtype=int)
    levels = [tuple(zero)]
    for sites in subsets(range(n)):
        d = zero.copy()
        d[list(sites)] = 1
        levels.append(tuple(d))
        d[sites[-1]] = 2
        levels.append(tuple(d))
    return levels


def measure(h, sites, strength, p, c):
    signals = {}
    for state in settings(len(sites)):
        u = np.zeros(len(h))
        u[sites] = strength * np.array(state)
        signals[state] = float(p @ np.linalg.solve(h + np.diag(u), c))
    return signals


def recover(signal, n):
    z = {(): 1.0}
    minors = {(): 1.0}
    bare = {}
    for sites in subsets(range(n)):
        stage = np.zeros(n, dtype=int)
        prefix = sites[:-1]
        stage[list(prefix)] = 1
        y0 = signal[tuple(stage)]
        stage[sites[-1]] = 1
        y1 = signal[tuple(stage)]
        stage[sites[-1]] = 2
        y2 = signal[tuple(stage)]
        if y1 == y2:
            raise ValueError(f"No measurable dose response at sites {sites}")
        b = ((y0 - y1) / (y1 - y2) - 1) / 2
        z[sites] = z[prefix] * (1 + b)
        minors[sites] = z[sites] - sum(
            value for k, value in minors.items() if set(k) <= set(sites)
        )
        if len(sites) == 1:
            bare[sites[0]] = b
    return {s: v / np.prod([bare[i] for i in s]) for s, v in minors.items()}


def hitting(h, i, j, avoid=None):
    active = np.arange(len(h)) != j
    if avoid is not None:
        active[avoid] = False
    u = np.zeros(len(h))
    u[j] = 1.0
    u[active] = np.linalg.solve(h[np.ix_(active, active)], -h[active, j])
    return u[i]


def symmetric_cycle(minors):
    pair = np.array([1 - minors[p] for p in ((0, 1), (1, 2), (0, 2))])
    total = minors[(0, 1, 2)] - 1 + sum(pair)
    geometric = 2 * np.sqrt(np.prod(pair))
    return pair, total, geometric


def cycle_affinity(minors):
    pair, total, geometric = symmetric_cycle(minors)
    small = (total - np.sqrt(max(0.0, total**2 - geometric**2))) / 2
    large = total - small
    return abs(
        np.log(large / small) + sum(np.log1p(-small / pair) - np.log1p(-large / pair))
    )


def affinity(h):
    return abs(sum(np.log(h[i, j] / h[j, i]) for i, j in ((0, 1), (1, 2), (2, 0))))


def test_network(rates, killing, sites, rng):
    h = operator(rates, killing)
    g = np.linalg.inv(h)
    n = len(sites)
    p, c = rng.uniform(0.2, 2.0, (2, len(h)))
    strengths = 2 / g.diagonal()[sites]
    y = measure(h, sites, strengths, p, c)
    inferred = recover(y, n)
    sub = g[np.ix_(sites, sites)]
    ref = sub / sub.diagonal()
    err = max(
        abs(inferred[s] - np.linalg.det(ref[np.ix_(s, s)])) for s in subsets(range(n))
    )
    # An independent solution with absorbing target boundary gives each first-passage probability.
    direct = np.array(
        [[1.0 if i == j else hitting(h, i, j) for j in sites] for i in sites]
    )
    np.testing.assert_allclose(direct, ref, atol=2e-12)
    assert err < 2e-10
    i, j, k = sites
    bypass = hitting(h, i, k, j) / hitting(h, i, k)
    pair, total, sym = symmetric_cycle(inferred)
    estimate = (1 - np.sqrt(pair[0] * pair[1] / pair[2])) / (1 - pair[1])
    return dict(
        principal_error=err,
        pairs=pair.tolist(),
        bypass=bypass,
        reversible_formula=estimate,
        cycle_excess=total - sym,
        inferred_affinity=cycle_affinity(inferred),
        trace_affinity=affinity(np.linalg.inv(sub)),
    )


def main():
    rng = np.random.default_rng(20261201)
    rows = []
    for n in (3, 7, 15):
        for reversible in (True, False):
            for _ in range(16):
                w = rng.lognormal(0.0, 0.8, (n, n))
                if reversible:
                    w = (w + w.T) / rng.uniform(0.3, 2.0, (n, 1))
                np.fill_diagonal(w, 0.0)
                res = test_network(
                    w, rng.uniform(0.4, 1.6, n), np.array([0, n // 2, n - 1]), rng
                )
                res.update(n=n, reversible=reversible)
                rows.append(res)
                assert abs(res["inferred_affinity"] - res["trace_affinity"]) < 3e-5
                if reversible:
                    assert abs(res["bypass"] - res["reversible_formula"]) < 2e-10
    # A triangle and its time-reversal can be observationally identical at all doses.
    rates = np.array([[0, 3, 1], [1, 0, 3], [3, 1, 0.0]])
    h = operator(rates, 0.4)
    p = np.array([1.0, 2.0, 3.0])
    sites = np.arange(3)
    ys = measure(h, sites, np.ones(3), p, p)
    reverse = measure(h.T, sites, np.ones(3), p, p)
    return dict(
        networks=rows,
        transpose_max_error=max(abs(y - reverse[x]) for x, y in ys.items()),
        test_triangle_affinity=affinity(h),
    )


if __name__ == "__main__":
    result = main()
    (OUT / "network-checks.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n"
    )
    print(
        len(result["networks"]), max(r["principal_error"] for r in result["networks"])
    )
