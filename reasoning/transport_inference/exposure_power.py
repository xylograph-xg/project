"""Power of direction and bounded-time tests in equally fast four-state rings."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json

import numpy as np
from scipy.linalg import expm
from scipy.stats import binom

from .drift_clock import universal
from .entrance_cycles import RUN


def weighted(s, phase, sink, cap, survival):
    kernel = np.linalg.solve(s * np.eye(4) - phase, sink)
    return kernel[0] - np.exp(-s * cap) * (survival @ kernel)


def main():
    rng = np.random.default_rng(73562)
    target = (1 + 0.5 / 4) ** -4
    slope = 4 * target / (2 - target) ** 3
    intercept = slope * target - universal(target)
    rows = []
    for v in (0, 0.2, 0.5, 0.65, 0.8, 0.9, 1):
        # A pair of jumps succeeds iff both directions match.
        cw = (1 + v) / 2
        p = cw * cw + (1 - cw) ** 2
        rate = 4 / p
        phase = rate * np.array(
            [[-1, 1, 0, 0], [1 - p, -1, p, 0], [0, 0, -1, 1], [0, 0, 1 - p, -1]]
        )
        sink = np.array([0, 0, 0, p * rate])
        shape = (500, 1000)
        sign = rng.random(shape) < cw
        second = rng.random(shape) < cw
        # On failure, retry pairs from the same site until success. Repeat at B.
        pairs = 1 + (sign != second) * rng.geometric(p, shape) + rng.geometric(p, shape)
        first = rng.exponential(1 / rate, shape)
        t = first + rng.gamma(2 * pairs - 1, 1 / rate)
        x = np.exp(-0.5 * t)
        for cap in (1.0, 2.0, 4.0, np.inf):
            survival = np.zeros(4) if np.isinf(cap) else expm(phase * cap)[0]
            tail = survival.sum()

            g, g4 = (weighted(s, phase, sink, cap, survival) for s in (0.5, 2.0))
            unseen = min(0.0, slope * np.exp(-0.5 * cap) - np.exp(-2 * cap))
            expected = slope * g - g4 + tail * unseen - intercept
            score = np.where(t <= cap, slope * x - x**4, unseen) - intercept
            assert abs(score.mean() - expected) < 0.0019
            loge = np.log1p(score).sum(axis=1)
            available = first <= cap
            total = available.sum(axis=1)
            plus = (available & sign).sum(axis=1)
            prob = np.minimum(
                1.0, 2 * binom.cdf(np.minimum(plus, total - plus), total, 0.5)
            )
            rows.append(
                {
                    "bias": v,
                    "cap": "infinite" if np.isinf(cap) else cap,
                    "censored_probability": tail,
                    "expected_score": expected,
                    "censor_robust_gap": universal(g) - (g4 + tail * np.exp(-2 * cap)),
                    "direction_reject": int((prob <= 0.05).sum()),
                    "timing_reject": int((loge >= np.log(20)).sum()),
                }
            )
    payload = {
        "trials": 500,
        "attempts": 1000,
        "alpha": 0.05,
        "seed": 73562,
        "s": 0.5,
        "ratio": 4,
        "target": target,
        "slope": slope,
        "intercept": intercept,
        "rows": rows,
    }
    (RUN / "drive-power.json").write_text(
        json.dumps(payload, indent=2, allow_nan=False) + "\n"
    )
    print(
        [(r["bias"], r["cap"], r["direction_reject"], r["timing_reject"]) for r in rows]
    )


if __name__ == "__main__":
    main()
