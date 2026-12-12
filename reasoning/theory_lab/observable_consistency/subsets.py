"""Construct one positive-denominator ratio curve for each feasible four-gate subset."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import itertools
import json

import numpy as np
from theory_lab.observable_consistency.gates import OUT, RESEARCH, error_interval, read_epr
from scipy.optimize import linprog


def curve(t, lower, upper):
    middle = (lower + upper) / 2
    # Work slightly inside the digitisation envelope, then verify the original bounds.
    width = 0.49999 * (upper - lower)
    for g in [1.0, 0.05, 3.0, 7.0, 12.0, 20.0, 0.001, *np.geomspace(0.01, 40, 80)]:
        x = (t - t[0]) / np.ptp(t)
        z = np.expm1(-g * x) / np.expm1(-g)
        design = np.column_stack([1 - z, z])
        lo, hi = middle - width, middle + width
        # N(0),N(T),D(0),D(T), minimum of endpoint denominators.
        up = np.column_stack([design, -hi[:, None] * design, np.zeros(4)])
        down = np.column_stack([-design, lo[:, None] * design, np.zeros(4)])
        rows = np.vstack([up, down, [0, 0, -1, 0, 1], [0, 0, 0, -1, 1]])
        fit = linprog(
            [0, 0, 0, 0, -1],
            A_ub=rows,
            b_ub=np.zeros(len(rows)),
            A_eq=[[0, 0, 1, 1, 0]],
            b_eq=[2],
            bounds=[(None, None)] * 2 + [(0, None)] * 3,
        )
        if fit.success and fit.x[4] > 1e-7:
            pred = (design @ fit.x[:2]) / (design @ fit.x[2:4])
            if np.all((pred >= lower) & (pred <= upper)):
                return {
                    "scaled_gap": g,
                    "endpoint_coefficients": fit.x[:4].tolist(),
                    "ratios": pred.tolist(),
                }
    return None


def main():
    ta = json.loads((RESEARCH / "triplet-ta-spectra/bands.json").read_text())
    group = ta["DCM300"]["groups"]["10-20-50-100-200-500-1000"]
    times = np.array([10, 20, 50, 100, 200, 500, 1000])

    def values(band, field):
        return np.array([group[band]["values"][str(t)][field] for t in times])

    transient = (
        times,
        values("730", "mOD"),
        values("660", "mOD"),
        values("730", "error_mOD"),
        values("660", "error_mOD"),
    )
    sets = [
        ("4CzIPN/1", 0.82, read_epr("4CzIPN", 1)),
        ("TMCz-BO/DCM300/730", 0.1, transient),
    ]
    results = {}
    for name, s, (t, a, b, ea, eb) in sets:
        lower, upper = error_interval(a, b, ea, eb, s)
        rows = []
        for ids in itertools.combinations(range(len(t)), 4):
            ix = list(ids)
            rows.append({"gates": ix, "curve": curve(t[ix], lower[ix], upper[ix])})
        results[name] = {
            "scale": s,
            "success": sum(r["curve"] is not None for r in rows),
            "quartets": rows,
        }
    (OUT / "subsets.json").write_text(
        json.dumps(results, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    main()
