"""Extremal colour transfer of a positive mixture of two calibrated angular responses."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import itertools
import json

import numpy as np
from theory_lab.observable_consistency.gates import OUT


def signals(endpoints, fraction):
    first, second = endpoints
    return first * fraction + second * (1 - fraction)


def spread(left, right):
    transfer = right / left
    return np.max(transfer) / np.min(transfer)


def common(left, right, interval=(0.0, 1.0)):
    # For each ordered band pair, maximize a ratio of two quadratics in x.
    A, B = (np.column_stack([p[1], p[0] - p[1]]) for p in (left, right))
    best = (1.0, interval[0])
    for i, j in itertools.permutations(range(A.shape[0]), 2):
        p0, p1, p2 = np.convolve(B[i], A[j])
        q0, q1, q2 = np.convolve(A[i], B[j])
        stationary = np.roots(
            [p2 * q1 - p1 * q2, 2 * (p2 * q0 - p0 * q2), p1 * q0 - p0 * q1]
        )
        points = [
            *interval,
            *[
                z.real
                for z in stationary
                if abs(z.imag) < 1e-10 and interval[0] < z.real < interval[1]
            ],
        ]
        for x in points:
            value = (p0 + x * (p1 + p2 * x)) / (q0 + x * (q1 + q2 * x))
            if value > best[0]:
                best = (float(value), float(x))
    actual = spread(signals(left, best[1]), signals(right, best[1]))
    assert np.isclose(best[0], actual)
    return best


def independent(left, right, left_bounds, right_bounds):
    return max(
        (float(spread(signals(left, x), signals(right, y))), x, y)
        for x, y in itertools.product(left_bounds, right_bounds)
    )


def main():
    left = np.array([[1.0, 0.1], [0.1, 1.0]])
    right = left * np.array([[1.0], [4.0]])
    peak, fraction = common(left, right)
    assert np.isclose(peak, 3.0625) and np.isclose(fraction, 2 / 3)
    # Each set of three measurements has independent unknown gains; the added source
    # is a known 2:3 linear blend. Relative calibrations agree up to a common scale.
    restored = []
    for panel, gain in [(left, [0.6, 2.0, 1.1]), (right, [1.7, 0.8, 0.74])]:
        U, V = panel * np.array(gain[:2])[:, None]
        W = gain[2] * (2 * panel[0] + 3 * panel[1])
        a, b = np.linalg.solve(np.stack([U, V]).T, W)
        response = np.stack([a * U / 2, b * V / 3])
        assert np.allclose(response, gain[2] * panel)
        restored.append(response)
    assert np.isclose(common(*restored)[0], peak)
    rng = np.random.default_rng(2601)
    largest = 0.0
    for _ in range(50):
        a, b = np.exp(rng.uniform(-2, 2, size=(2, 2, 5)))
        truth, _ = common(a, b)
        grid = np.linspace(0, 1, 2001)[:, None]
        ratio = signals(b, grid) / signals(a, grid)
        exhaustive = max(ratio.max(1) / ratio.min(1))
        largest = max(largest, truth - exhaustive)
        assert -1e-8 <= truth - exhaustive < 1e-3 * truth
        bounds = ((0.12, 0.63), (0.26, 0.87))
        corner = independent(a, b, *bounds)[0]
        trials = np.array(
            [
                spread(
                    signals(a, rng.uniform(*bounds[0])),
                    signals(b, rng.uniform(*bounds[1])),
                )
                for _ in range(40)
            ]
        )
        assert max(trials) <= corner + 1e-10
    result = {
        "source": "analytic calibration design, not measured device endpoint responses",
        "device_2": left.tolist(),
        "device_3": right.tolist(),
        "pure_spreads": [float(spread(left[i], right[i])) for i in range(2)],
        "equal_parts": float(spread(signals(left, 0.5), signals(right, 0.5))),
        "common_fraction_max": {"spread": peak, "fraction": fraction},
        "independent_fraction_max": independent(left, right, (0.0, 1.0), (0.0, 1.0)),
        "numerical_checks": 50,
        "grid_lower_vs_exact_largest_difference": largest,
    }
    (OUT / "orientation.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n"
    )
    print(result)


if __name__ == "__main__":
    main()
