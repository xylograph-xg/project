"""Exact single-cycle obstruction and Perron roots for consecutive set entrances."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json

import numpy as np
import sympy as sy
from scipy.linalg import cholesky, solve_triangular, svdvals

from .commute import laplacian
from .endpoint_sets import hit_matrices
from .entrance_cycles import GRAPHS, RUN, matrices, phase_law
from .entrance_proof import set_transform, variance_check
from .frequency_ratio import lower_second


def exact_partition():
    w = sy.zeros(4)
    for i, j, c in ((0, 2, 1), (1, 3, 1), (2, 3, 3)):
        w[i, j] = w[j, i] = c
    mass = [1, 3, 2, 1]
    a, b = [0, 1], [2, 3]
    lap = sy.diag(*list(w * sy.ones(4, 1))) - w
    s = sy.symbols("s")
    forward = set_transform(lap, mass, a, b, s)
    back = set_transform(lap, mass, b, a, s)
    palm = sy.Matrix([[sy.Rational(1, 2)] * 2])
    g = sy.factor((palm * forward * back * sy.ones(2, 1))[0])
    # Second solver: forward-phase A, backward-phase B, then absorption on return.
    q = -sy.diag(*[1 / sy.Integer(m) for m in mass]) * lap
    phases = q.copy()
    phases[2:, :2] = sy.zeros(2)
    absorb = -phases * sy.ones(4, 1)
    independent = (
        palm.row_join(sy.zeros(1, 2)) * (s * sy.eye(4) - phases).inv() * absorb
    )[0]
    assert sy.cancel(g - independent) == 0
    x, y = g.subs(s, 10), g.subs(s, 40)
    # 1/sqrt(y)+3 > 4/sqrt(x) iff 6/sqrt(y) > 16/x - 1/y - 9.
    rhs = 16 / x - 1 / y - 9
    witness = 36 / y - rhs**2
    assert rhs > 0 and witness > 0
    cv = sy.factor(g.diff(s, 2).subs(s, 0) / g.diff(s).subs(s, 0) ** 2 - 1)
    blocks = []
    for count in (1, 2, 3, 4, 8):
        values = []
        for weight in (10, 40):
            kernel = forward.subs(s, weight) * back.subs(s, weight)
            transform = (palm * kernel**count * sy.ones(2, 1))[0]
            values.append(float(sy.root(transform, count)))
        small, large = values
        blocks.append(
            {
                "count": count,
                "root_pair": values,
                "gap_n1": large - lower_second(small, 4, 1),
            }
        )
    assert blocks[1]["gap_n1"] < 0 < blocks[2]["gap_n1"]
    coefficient = sy.limit(s * s * g, s, sy.oo)
    assert coefficient == (palm.row_join(sy.zeros(1, 2)) * phases * absorb)[0]
    return {
        "finite_blocks": blocks,
        "high_frequency_coefficient": str(coefficient),
        "transform": str(g),
        "s1": 10,
        "s2": 40,
        "g1": str(x),
        "g2": str(y),
        "positive_witness": str(witness),
        "gap": float(y - (1 + 4 * (x ** sy.Rational(-1, 2) - 1)) ** -2),
        "cv2": str(cv),
    }


def exact_gateways():
    weights = sy.zeros(6)
    for i, c in enumerate((2, 3, 1, 5, 7)):
        weights[i, i + 1] = weights[i + 1, i] = c
    mass = [5, 2, 4, 3, 1, 9]
    lap = sy.diag(*list(weights * sy.ones(6, 1))) - weights
    killing = [0, sy.Rational(1, 4), 0, 1, 0, sy.Rational(1, 2)]
    killed = lap + sy.diag(*[m * k for m, k in zip(mass, killing)])
    s = sy.Symbol("s")
    f = set_transform(killed, mass, [0, 1], [4, 5], s)
    back = set_transform(killed, mass, [4, 5], [0, 1], s)
    law = sy.factor((sy.Matrix([[0, 1]]) * f * back * sy.ones(2, 1))[0])
    singleton = (
        set_transform(killed, mass, [1], [4], s)
        * set_transform(killed, mass, [4], [1], s)
    )[0]
    assert sy.cancel(law - singleton) == 0
    return {
        "a": [0, 1],
        "b": [4, 5],
        "active": [1, 4],
        "transform": str(law),
        "n_edges": 3,
    }


def perron(w, m, a, b, k, s):
    h = laplacian(w) + np.diag(m * (s + k))
    terminal = np.r_[a, b]
    core = np.setdiff1d(np.arange(len(m)), terminal)

    def hit(start, target):
        keep = np.setdiff1d(np.arange(len(m)), target)
        return np.linalg.solve(h[np.ix_(keep, keep)], w[np.ix_(keep, target)])[
            np.searchsorted(keep, start)
        ]

    kernel = hit(a, b) @ hit(b, a)
    root = np.max(np.linalg.eigvals(kernel).real)
    block = h[np.ix_(terminal, terminal)].copy()
    if len(core):
        coupling = h[np.ix_(core, terminal)]
        block -= coupling.T @ np.linalg.solve(h[np.ix_(core, core)], coupling)
    left = cholesky(block[: len(a), : len(a)], lower=True)
    right = cholesky(block[len(a) :, len(a) :], lower=True)
    cross = solve_triangular(left, -block[: len(a), len(a) :], lower=True)
    weighted = solve_triangular(right, cross.T, lower=True).T
    singular = svdvals(weighted)[0] ** 2
    return kernel, root, abs(root / singular - 1)


def mirrored_eigenvalue(w, mass, a, b, killing, root):
    """Build a periodic double cell with opposite twists and shared endpoint nodes."""
    tilt = np.arccosh(1 / np.sqrt(root))
    interior = np.setdiff1d(np.arange(len(w)), np.r_[a, b])
    size = len(w) + len(interior)
    rows = np.arange(len(w))
    reflected = rows.copy()
    reflected[interior] = np.arange(len(w), size)
    coordinate = np.zeros(len(w))
    coordinate[b] = 1.0
    op = np.zeros((size, size))
    capacity = np.zeros(size)
    for copy, sign in ((rows, 1.0), (reflected, -1.0)):
        delta = coordinate[None, :] - coordinate[:, None]
        conduct = w * np.exp(sign * tilt * delta)
        op[np.ix_(copy, copy)] += conduct - np.diag(w.sum(axis=1) + mass * killing)
        capacity[copy] += mass
    return max(np.linalg.eigvals(op / capacity[:, None]).real)


def finite_blocks(w, m, a, b, steps):
    lap = laplacian(w)
    p, f, f2 = hit_matrices(lap, m, a, b)
    q, r, r2 = hit_matrices(lap, m, b, a)
    kernel = p @ q
    joint = f @ q + p @ r
    moment2 = f2 @ q + 2 * f @ r + p @ r2
    nu, loc, op, _, tau = phase_law(w, m, a, b)
    single = (nu @ moment2).sum() / tau**2 - 1
    lag = np.eye(len(a))
    from_cov = steps * single
    covariances = []
    for j in range(1, steps):
        cov = (nu @ joint @ lag @ joint).sum() / tau**2 - 1
        from_cov += 2 * (steps - j) * cov
        covariances.append(cov)
        lag = lag @ kernel
    # A block absorbs into the specific next A microstate, which starts the next block.
    nodes = np.arange(len(m))
    back = np.setdiff1d(nodes, a)
    exits = np.zeros((len(op), len(op)))
    exits[np.ix_(np.arange(len(op) - len(back), len(op)), loc)] = (
        w[np.ix_(back, a)] / m[back, None]
    )
    augmented = np.kron(np.eye(steps), op) - np.kron(
        np.diag(np.ones(steps - 1), 1), exits
    )
    first = np.linalg.solve(augmented, np.ones(len(augmented)))
    second = nu @ np.linalg.solve(augmented, 2 * first)[loc]
    per_cycle = (second / tau**2 - steps**2) / steps
    floor = variance_check(w, m, a, b)["floor"]
    error = abs(per_cycle - from_cov / steps) / (1 + per_cycle)
    assert error < 2e-8 and per_cycle >= floor - 2e-8
    return {
        "steps": steps,
        "variance_per_cycle": per_cycle,
        "first_cov": covariances[0],
        "floor": floor,
        "relative_error": error,
    }


def main():
    rng = np.random.default_rng(266281)
    rows = []
    finite = []
    for name, graph in GRAPHS.items():
        for trial in range(42):
            w, m, a, b = matrices(
                graph, rng.uniform(-3, 3, graph[0] + len(graph[-1]) - 2)
            )
            nu, _, _, _, tau = phase_law(w, m, a, b)
            k = rng.uniform(0, 3, len(m)) / tau if trial % 2 else np.zeros(len(m))
            if trial < 8:
                finite.append(dict(graph=name, **finite_blocks(w, m, a, b, 2 + trial)))
            d = len(m) - len(a) - len(b) + 1
            s = np.exp(rng.uniform(-2, 2)) / tau
            kernel, root, error = perron(w, m, a, b, k, s)
            _, large, e2 = perron(w, m, a, b, k, 4 * s)
            mirror_error = abs(mirrored_eigenvalue(w, m, a, b, k, root) - s) / (
                s + 1 / tau
            )
            assert mirror_error < 3e-7
            gap = large / lower_second(root, 4, d) - 1
            assert gap > -1e-9 and max(error, e2) < 1e-8
            # For a strictly positive eigenvector the min/max ratios bound every mth-root moment.
            vals, vecs = np.linalg.eig(kernel)
            vec = abs(vecs[:, np.argmax(vals.real)].real)
            vec /= max(vec)
            law = nu.copy()
            logmass = 0.0
            for _ in range(64):
                law = law @ kernel
                scale = sum(law)
                logmass += np.log(scale)
                law /= scale
            estimate = np.exp(logmass / 64)
            factor = nu @ vec
            assert (
                root * factor ** (1 / 64) - 1e-9
                <= estimate
                <= root * (factor / min(vec)) ** (1 / 64) + 1e-9
            )
            rows.append(
                {
                    "graph": name,
                    "killed": bool(trial % 2),
                    "root": root,
                    "single": nu @ kernel @ np.ones(len(a)),
                    "root64": estimate,
                    "mirror_error": mirror_error,
                    "perron_error": max(error, e2),
                    "bound_gap": gap,
                }
            )
    report = {
        "exact": exact_partition(),
        "gateways": exact_gateways(),
        "rows": rows,
        "finite": finite,
    }
    (RUN / "memory-checks.json").write_text(
        json.dumps(report, indent=2, allow_nan=False) + "\n"
    )
    print(
        report["exact"],
        "max root error",
        max(r["perron_error"] for r in rows),
        "least gap",
        min(r["bound_gap"] for r in rows),
    )


if __name__ == "__main__":
    main()
