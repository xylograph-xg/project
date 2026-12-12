"""A distribution-free bounded-score test with a prespecified alternative and censor time."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json
import numpy as np

from . import OUT
from .drift_clock import universal
from .frequency_ratio import lower_second
from .laplace_bound import laplace_floor


def mixture_check():
    rng = np.random.default_rng(86732)
    error = []
    for n in (1, 2, 3, 8, 20):
        x = np.geomspace(0.03, 55.0, 601)
        base = laplace_floor(x, n)
        for ratio in (1.5, 4.0, 10.0):
            y = laplace_floor(ratio * x, n)
            np.testing.assert_allclose(lower_second(base, ratio, n), y, atol=2e-14)
            secant = np.diff(y) / np.diff(base)
            assert max(np.diff(secant)) < 0.0
            for _ in range(8):
                w = rng.uniform(size=len(x))
                w /= w.sum()
                error.append(w @ y - lower_second(w @ base, ratio, n))
    return min(error)


def simulations():
    rng = np.random.default_rng(45826)
    s = 0.5
    cap = 4.0
    n = 32
    target = (1 + s / 4) ** -4
    slope = 4 * target / (2 - target) ** 3
    intercept = slope * target - universal(target)
    bet = 1.0
    assert 1 + bet * (min(0.0, slope - 1) - intercept) > 0.0
    rates = 2 * n * n * (1 - np.cos((2 * np.arange(n) + 1) * np.pi / (2 * n)))
    counts = np.array([250, 1000, 2500])
    results = {}
    for case in ("driven", "equilibrium", "mixed_equilibrium"):
        rejected = np.zeros(len(counts))
        crossings = np.zeros(len(counts))
        censored = 0
        for _ in range(20):
            shape = (25, counts[-1])
            if case == "driven":
                t = rng.gamma(4.0, 0.25, shape)
            else:
                t = np.zeros(shape)
                for rate in rates:
                    t += rng.gamma(2.0, 1 / rate, shape)
                if case == "mixed_equilibrium":
                    t *= rng.choice([0.6, 1.6], size=shape)
            x = np.exp(-s * t)
            score = slope * x - x**4
            # Concavity makes the minimum on a censored interval one of its endpoints.
            xc = np.exp(-s * cap)
            score[t > cap] = min(0.0, slope * xc - xc**4)
            censored += int(sum((t > cap).ravel()))
            loge = np.cumsum(np.log1p(bet * (score - intercept)), axis=1)
            rejected += (loge[:, counts - 1] >= np.log(20.0)).sum(axis=0)
            crossings += (
                np.maximum.accumulate(loge, axis=1)[:, counts - 1] >= np.log(20.0)
            ).sum(axis=0)
        results[case] = dict(
            trials=500,
            counts=counts.tolist(),
            censored=censored,
            fixed=(rejected / 500).tolist(),
            ever=(crossings / 500).tolist(),
        )
    return results


if __name__ == "__main__":
    data = dict(min_jensen_gap=mixture_check(), tests=simulations())
    (OUT / "finite-test.json").write_text(
        json.dumps(data, indent=2, allow_nan=False) + "\n"
    )
    print(data)
