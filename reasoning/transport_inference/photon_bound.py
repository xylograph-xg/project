"""Even matched response and directional closure under a controlled circulation."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json
import numpy as np
from scipy.linalg import eigh

from . import OUT
from .interventions import operator


def matched_bounds(base, skew, eps):
    vals, vec = eigh(base)
    invroot = (vec / np.sqrt(vals)) @ vec.T
    tau = (eps * np.linalg.norm(invroot @ skew @ invroot, ord=2)) ** 2
    logcost = 0.95 * np.log(0.95 / 0.05) + 0.05 * np.log(0.05 / 0.95)
    return dict(
        tau=tau,
        adaptive_floor=logcost / (np.log1p(tau) - tau / (1 + tau)),
        fixed_floor=-np.log(1 - 0.9**2) / (1 - 1 / np.sqrt(1 + tau)) ** 2,
    )


def main():
    # All rates measured in units of the unperturbed jump rate.
    W = np.ones((3, 3)) - np.eye(3)
    base = operator(W, 0.65)
    skew = np.array([[0, 1, -1], [-1, 0, 1], [1, -1, 0.0]])
    p = np.array([1.0, 0.7, 0.3])
    u = np.diag([0.5, 1.0, 2.0])
    g0 = np.linalg.inv(base)
    finv = np.linalg.inv(base + u)
    f0 = p @ finv @ p
    edges = ~np.eye(3, dtype=bool)
    result = []
    for eps in (0.01, 0.02, 0.04, 0.08, 0.16, 0.32):
        g = np.linalg.inv(base + eps * skew)
        f = p @ np.linalg.solve(base + u + eps * skew, p)
        info = matched_bounds(base, skew, eps)
        assert f0 / (1 + info["tau"]) - 1e-12 <= f <= f0 + 1e-12
        edge_ratio = g[edges] / g0[edges]
        d0 = np.mean(-np.log(edge_ratio) - 1 + edge_ratio)
        logcost = 0.9 * np.log(19.0)
        result.append(
            dict(
                eps=eps,
                **info,
                matched_relative_change=1 - f / f0,
                reciprocal_cycle=3 * np.log(g[0, 1] / g[1, 0]),
                matched_design_N0=-np.log(0.19) / (1 - np.sqrt(f / f0)) ** 2,
                directional_simple_KL_floor=logcost / d0,
            )
        )
    return result


if __name__ == "__main__":
    rows = main()
    (OUT / "photon-bounds.json").write_text(json.dumps(rows, indent=2) + "\n")
    print(
        [
            (
                r["eps"],
                round(r["adaptive_floor"]),
                round(r["directional_simple_KL_floor"]),
            )
            for r in rows
        ]
    )
