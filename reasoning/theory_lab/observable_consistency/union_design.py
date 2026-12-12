"""Choose contiguous subwindows subject to measured blank coverage; audit angular conditioning."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import itertools
import json

import numpy as np
from theory_lab.observable_consistency.gates import OUT
from theory_lab.observable_consistency.union_gate import critical_radius, pooled_data


def designs(sample, ruler):
    pooled, t = pooled_data(sample)
    center, blank = {
        "overlap": ((-500, -80), (-500, -80)),
        "early": ((-540, -460), (-460, -40)),
        "late": ((-120, -40), (-540, -120)),
    }[ruler]
    if ruler != "overlap":
        pooled -= pooled[:, (t >= center[0]) & (t < center[1])].mean(1)[:, None]
    # Store integrals in units of an 80 ns window; using raw sums maintains additivity.
    integrals = {}
    noise = {}
    for units in range(1, 6):
        width = 80 * units
        slide = (
            np.lib.stride_tricks.sliding_window_view(pooled, width, axis=1).sum(-1) / 80
        )
        integrals[units] = slide
        noise[units] = np.max(
            abs(
                slide[
                    :,
                    (t[: -width + 1] >= blank[0])
                    & (t[: -width + 1] + width <= blank[1]),
                ]
            ),
            axis=1,
        )
    rows = {}
    for left, right in itertools.product(range(1, 5), repeat=2):
        both = left + right
        if both > 5:
            continue
        for start in range(160, 1441 - both * 80, 80):
            mid = start + left * 80
            end = mid + right * 80
            signals = [
                0.7 * integrals[left][:, start - t[0]],
                1.4 * integrals[right][:, mid - t[0]],
                0.8 * integrals[both][:, start - t[0]],
            ]
            assert np.allclose(signals[2], 0.8 * (signals[0] / 0.7 + signals[1] / 1.4))
            errors = [0.7 * noise[left], 1.4 * noise[right], 0.8 * noise[both]]
            tolerance = min(
                critical_radius(signals, errors, k) for k in (2 / 1.1, 2 * 1.1)
            )
            u, v, _ = signals
            cosine = u @ v / (np.linalg.norm(u) * np.linalg.norm(v))
            angle = float(np.arccos(np.clip(cosine, -1, 1)))
            # At equal contributions: limiting angular error that permits a 1.1 factor.
            phi = float(np.arctan(0.1 / 2.1 * np.tan(angle / 2)))
            assert abs(np.sin(angle / 2 + phi) / np.sin(angle / 2 - phi) - 1.1) < 1e-8
            rows[f"{start}-{mid}-{end}"] = {
                "tolerance": tolerance,
                "angle_deg": float(np.degrees(angle)),
                "balanced_phi_deg": float(np.degrees(phi)),
            }
    return rows


def main():
    cases = {
        f"{s}/{r}": designs(s, r)
        for s in ("4CzIPN", "2CzPN")
        for r in ("overlap", "early", "late")
    }
    best = {
        s: max(rows, key=lambda k: rows[k]["tolerance"]) for s, rows in cases.items()
    }
    robust = max(
        next(iter(cases.values())),
        key=lambda k: min(rows[k]["tolerance"] for rows in cases.values()),
    )
    for s, rows in cases.items():
        print(s, best[s], rows[best[s]]["tolerance"], robust, rows[robust]["tolerance"])
    result = {"cases": cases, "best": best, "joint": robust}
    (OUT / "union-design.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    main()
