"""Precision of a full A-to-B-to-A first-passage cycle in a reversible network."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json

import numpy as np
from scipy.linalg import solve

from . import OUT


def laplacian(weights):
    return np.diag(weights.sum(axis=1)) - weights


def passage_moments(backward, start, target, continuous=True):
    keep = np.arange(len(backward)) != target
    reduced = backward[np.ix_(keep, keep)]
    mean = solve(reduced, np.ones(len(reduced)))
    rhs = 2 * mean if continuous else 2 * mean - 1
    second = solve(reduced, rhs)
    i = np.count_nonzero(keep[:start])
    return mean[i], second[i] - mean[i] ** 2


def round_trip(backward, a, b, continuous=True):
    f = passage_moments(backward, a, b, continuous)
    r = passage_moments(backward, b, a, continuous)
    mean = f[0] + r[0]
    return mean, (f[1] + r[1]) / mean**2


def current_coordinates(lap, a, b):
    h = np.zeros(len(lap))
    h[b] = 1.0
    keep = (np.arange(len(lap)) != a) & (np.arange(len(lap)) != b)
    grounded = lap[np.ix_(keep, keep)]
    if keep.any():
        h[keep] = solve(grounded, -lap[keep, b], assume_a="pos")
    resistance = 1 / (lap[b] @ h)
    return h, keep, grounded, resistance


def decompose(weights, mass, a, b):
    lap = laplacian(weights)
    h, keep, grounded, resistance = current_coordinates(lap, a, b)
    mu = mass / mass.sum()
    order = np.argsort(h)
    levels = h[order]
    widths = np.diff(levels)
    middle = (levels[:-1] + levels[1:]) / 2
    steps = np.cumsum(mu[order])[:-1]
    mismatch = 2 * np.sum(widths * (steps - middle) ** 2)
    mesh = np.sum(widths**3) / 6
    brownian = np.minimum.outer(h, h) - np.outer(h, h)
    exit_form = (
        mu[keep] @ solve(grounded, mu[keep], assume_a="pos") if keep.any() else 0.0
    )
    remainder = 2 * (exit_form / resistance - mu @ brownian @ mu)
    return dict(
        mesh=mesh,
        mismatch=mismatch,
        topology_excess=remainder,
        mean=resistance * mass.sum(),
        floor=1 / 3 + 1 / (6 * (len(mass) - 1) ** 2),
    )


def path(n):
    off = np.ones(n - 1)
    return np.diag(off, 1) + np.diag(off, -1)


def compare(weights, mass, a, b):
    backward = laplacian(weights) / mass[:, None]
    mean, cv2 = round_trip(backward, a, b)
    parts = decompose(weights, mass, a, b)
    reconstructed = 1 / 3 + parts["mesh"] + parts["mismatch"] + parts["topology_excess"]
    np.testing.assert_allclose([mean, cv2], [parts["mean"], reconstructed], rtol=3e-11)
    assert parts["topology_excess"] >= -1e-10 and cv2 >= parts["floor"] - 1e-10
    return dict(cv2=cv2, n=len(mass), identity_error=abs(cv2 - reconstructed), **parts)


def main():
    rng = np.random.default_rng(19771105)
    samples, sharp, path_cases = [], [], []
    for n in (2, 3, 4, 7, 13, 25):
        chain = path(n)
        m = np.ones(n)
        m[[0, -1]] = 0.5
        sharp.append(compare(chain, m, 0, n - 1))
        for _ in range(25):
            r = np.exp(rng.uniform(-2, 2, n - 1))
            weights = np.diag(r, 1) + np.diag(r, -1)
            mass = np.exp(rng.uniform(-2, 2, n))
            path_cases.append(compare(weights, mass, 0, n - 1))
            edges = np.triu(
                (rng.uniform(size=(n, n)) < 0.22) * np.exp(rng.uniform(-2, 2, (n, n))),
                2,
            )
            a, b = rng.choice(n, 2, replace=False)
            samples.append(compare(weights + edges + edges.T, mass, a, b))
    # Directed near-unidirectional cycles: unit mean residence scale is arbitrary.
    rings = []
    for n in (3, 4, 8):
        cw = np.roll(np.eye(n), 1, axis=1)
        for back in (0.0, 0.001, 0.03, 0.2, 1.0):
            h = laplacian(cw + back * cw.T)
            mean, cv2 = round_trip(h, 0, n // 2)
            rings.append(dict(n=n, back=back, mean=mean, cv2=cv2))
    # Symmetric two-state discrete jumps are deterministic for transition probability one.
    sampled = []
    for jump in (0.1, 0.49, 0.9, 1.0):
        p = (1 - jump) * np.eye(2) + jump * path(2)
        h = np.eye(2) - p
        mean, dcv = round_trip(h, 0, 1, continuous=False)
        _, ccv = round_trip(h, 0, 1)
        np.testing.assert_allclose(dcv + 1 / mean, ccv)
        sampled.append(
            dict(jump=jump, mean_ticks=mean, observed_cv2=dcv, corrected=ccv)
        )
    out = dict(
        random_graphs=samples,
        random_paths=path_cases,
        sharp_paths=sharp,
        directed_rings=rings,
        discrete=sampled,
    )
    (OUT / "commute-checks.json").write_text(
        json.dumps(out, indent=2, allow_nan=False) + "\n"
    )
    print(
        "largest identity error",
        max(row["identity_error"] for row in samples + path_cases),
    )
    print(
        "sharp",
        [(r["n"], r["cv2"]) for r in sharp],
        "max topology gap",
        max(r["topology_excess"] for r in samples),
    )


if __name__ == "__main__":
    main()
