"""Finite-count joint filter tests for a fixed two-source spectral model."""

from functools import lru_cache
import hashlib
import json
import numpy as np
from scipy.stats import hypergeom

from theory_lab.spectral_gate_cone import GATES, RUN


@lru_cache(maxsize=100000)
def critical_successes(n1, n2, m, odds):
    """Conservative 5% cutoff for the conditional odds-ratio test at fixed margins."""
    lower, upper = max(0, m - n2), min(m, n1)
    if upper == lower:
        return upper + 1

    # The ratio mass[k+1]/mass[k] decreases with k.
    def ratio(k):
        return odds * (n1 - k) * (m - k) / ((k + 1) * (n2 - m + k + 1))

    low, high = lower, upper
    while low < high:
        mid = (low + high) // 2
        if ratio(mid) > 1:
            low = mid + 1
        else:
            high = mid
    mode = low
    width = int(np.ceil(6 * np.sqrt(n1 + n2) + 12))
    start, end = max(lower, mode - width), min(upper, mode + width)
    grid = np.arange(start, end, dtype=float)
    steps = (
        np.log(odds)
        + np.log(n1 - grid)
        + np.log(m - grid)
        - np.log(grid + 1)
        - np.log(n2 - m + grid + 1)
    )
    logmass = np.r_[0.0, np.cumsum(steps)]
    mass = np.exp(logmass - logmass.max())
    # Put a geometric upper bound on every omitted right-tail outcome. Ignoring
    # the omitted mass in the denominator makes the resulting test conservative.
    tail = 0.0
    if end < upper:
        r = ratio(end)
        tail = mass[-1] * r / (1 - r)
    suffix = (np.cumsum(mass[::-1])[::-1] + tail) / mass.sum()
    passing = np.flatnonzero(suffix <= 0.05 - 1e-12)
    return (
        int(start + passing[0])
        if len(passing)
        else (end + 1 if tail / mass.sum() <= 0.05 - 1e-12 else upper + 1)
    )


def pair_pass(x, y, n1, n2, k):
    m = x + y
    if k == 1.0:
        return hypergeom.sf(x - 1, n1 + n2, m, n1) <= 0.05 - 1e-12
    totals, inv = np.unique(m, return_inverse=True)
    cut = np.array([critical_successes(n1, n2, int(v), k * k) for v in totals])
    return x >= cut[inv]


def simulate(p, weights, n, k, repeats, seed):
    rng = np.random.default_rng(seed)
    counts = np.stack(
        [rng.multinomial(ni, pi, size=repeats) for ni, pi in zip(n, p)], axis=1
    )
    passed = np.ones(repeats, dtype=bool)
    for i, w in enumerate(weights):
        accepted = counts[:, :, w == 1].sum(axis=2)
        for b in np.flatnonzero((w > 0) & (w < 1)):
            accepted += rng.binomial(counts[:, :, b], w[b])
        for j in range(3):
            if i == j:
                continue
            idx = np.flatnonzero(passed)
            if not len(idx):
                return 0
            passed[idx] = pair_pass(
                accepted[idx, i], accepted[idx, j], int(n[i]), int(n[j]), k
            )
    return int(passed.sum())


def stable_seed(key, batch=0):
    b = hashlib.sha256(json.dumps([key, batch], sort_keys=True).encode()).digest()
    return int.from_bytes(b[:8], byteorder="big")


def materials():
    raw = json.loads((RUN / "bands.json").read_bytes())["panels"]
    result = {}
    for key, d in raw.items():
        v = np.array([d["1.0"][g]["central"] for g in GATES[:3]])
        result[key] = v / v.sum(axis=1, keepdims=True)
    return result


def wilson(successes, total):
    z = 1.959963984540054
    p = successes / total
    d = 1 + z * z / total
    c = (p + z * z / (2 * total)) / d
    h = z * np.sqrt(p * (1 - p) / total + z * z / (4 * total**2)) / d
    return [float(max(0, c - h)), float(min(1, c + h))]
