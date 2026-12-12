"""Detection thresholds in continuum and four-state circulating rings."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json
import numpy as np

from . import OUT
from .commute import laplacian
from .laplace_bound import target_transform


def universal(x):
    return (x / (2 - x)) ** 2


def continuum(b, x):
    return (np.cosh(b) / np.cosh(np.sqrt(b * b + x))) ** 2


def main():
    rows = []
    for b in (0.0, 0.08, 0.4, 1.0, 2.5):
        for x in (0.1, 0.5, 2.0):
            g = continuum(b, x)
            violation = universal(g) - continuum(b, 4 * x)
            if b:
                assert violation > 0
            # Discrete rates approximate D=1, L=2, v=2b on the unit half-ring.
            n = 80
            dx = 2 / n
            cw = np.roll(np.eye(n), 1, axis=1)
            w = (1 / dx**2 + b / dx) * cw + (1 / dx**2 - b / dx) * cw.T
            h = laplacian(w) + np.eye(n) * x
            discrete = target_transform(h, 0, n // 2) * target_transform(h, n // 2, 0)
            rows.append(
                dict(
                    b=b, x=x, gamma=g, violation=violation, grid_error=abs(g - discrete)
                )
            )
    four = []
    for speed in (0.0, 0.2, 0.5, 0.65, 0.9, 1.0):
        p = (1 + speed**2) / 2
        cw = np.roll(np.eye(4), 1, axis=1)
        rates = (1 + speed) / 2 * cw + (1 - speed) / 2 * cw.T
        for s in (0.01, 0.12, 0.6):

            def at(s):
                h = laplacian(rates) + s * np.eye(4)
                measured = target_transform(h, 0, 2) * target_transform(h, 2, 0)
                expected = (1 + 2 * s / p + s * s / p) ** -2
                np.testing.assert_allclose(measured, expected, rtol=2e-12)
                return measured

            gap = universal(at(s)) - at(4 * s)
            assert (gap > 0) == (s < np.sqrt(6 * p) - 2)
            four.append(dict(bias=speed, s=s, cv2=0.5 - p / 4, gap=gap))
    (OUT / "drift-checks.json").write_text(
        json.dumps(dict(continuum=rows, four=four), indent=2) + "\n"
    )
    print("largest 80-node continuum error", max(r["grid_error"] for r in rows))


if __name__ == "__main__":
    main()
