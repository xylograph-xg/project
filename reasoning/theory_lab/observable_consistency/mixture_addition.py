"""Test optical additivity on independently prepared solutions with exact recipe relations."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import itertools
import json
from fractions import Fraction

import numpy as np
from theory_lab.observable_consistency.dorrit import RUN, band_measurement, inputs
from theory_lab.observable_consistency.union_gate import critical_radius, ratios


def coefficients(a, b, c):
    # Find an invertible pair of chemical coordinates, then check all four exactly.
    for i, j in itertools.combinations(range(len(a)), 2):
        det = a[i] * b[j] - a[j] * b[i]
        if not det:
            continue
        x = (c[i] * b[j] - c[j] * b[i]) / det
        y = (a[i] * c[j] - a[j] * c[i]) / det
        if min(x, y) > 0 and all(x * u + y * v == w for u, v, w in zip(a, b, c)):
            return x, y
        return None
    return None


def compare(signals, errors):
    fixed = critical_radius(signals, errors, 1.0)
    lo, hi = 0.0, fixed + 1e-8
    for _ in range(30):
        mid = (hi + lo) / 2
        if ratios(signals, errors, mid) is None:
            lo = mid
        else:
            hi = mid
    ranges = {str(e): ratios(signals, errors, e) for e in (0.01, 0.02, 0.05)}
    assert hi <= fixed + 1e-7
    return {
        "min_free_gain": hi,
        "min_equal_source_gains": fixed,
        "ratio_bounds": ranges,
    }


def main():
    eem, conc, ids, em, ex = inputs()
    recipes = {}
    measured = {}
    for idx, number in enumerate(ids):
        signal = eem["data"][idx]
        measurement = band_measurement(signal, em, ex)
        if measurement is None:
            continue
        y, peaks = measurement
        recipes[int(number)] = [Fraction(str(float(x))) for x in conc["data"][idx]]
        measured[int(number)] = (y * peaks[:, None], peaks)
    rows = []
    for na, nb in itertools.combinations(sorted(recipes), 2):
        for nc in sorted(recipes):
            if nc in (na, nb):
                continue
            coef = coefficients(recipes[na], recipes[nb], recipes[nc])
            if coef is None:
                continue
            wa, wb = map(float, coef)
            conditions = []
            for j, excitation in enumerate((235, 255, 275)):
                reads = []
                errors = []
                for n, weight in [(na, wa), (nb, wb), (nc, 1.0)]:
                    spectrum, peak = measured[n]
                    reads.append(weight * spectrum[j])
                    errors.append(np.full(spectrum.shape[1], weight * peak[j]))
                conditions.append(
                    {"excitation_nm": excitation, **compare(reads, errors)}
                )
            rows.append(
                {
                    "sources": [na, nb],
                    "target": nc,
                    "recipe_weights": [str(x) for x in coef],
                    "conditions": conditions,
                }
            )
    (RUN / "mixture-addition.json").write_text(
        json.dumps(rows, indent=2, allow_nan=False) + "\n"
    )
    for r in rows:
        print(
            r["sources"],
            r["target"],
            [
                (
                    round(100 * c["min_free_gain"], 2),
                    round(100 * c["min_equal_source_gains"], 2),
                )
                for c in r["conditions"]
            ],
        )


if __name__ == "__main__":
    main()
