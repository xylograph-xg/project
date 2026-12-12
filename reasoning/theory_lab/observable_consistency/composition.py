"""Bound molar fractions conditional on measured pure standards and per-excitation gain."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json

import numpy as np
from theory_lab.observable_consistency.dorrit import FULL, RUN, band_measurement, inputs
from scipy.optimize import linprog


def standards():
    eem, recipes, numbers, emission, excitation = inputs()
    names = [str(x).strip() for x in recipes["label"][1, 0]]
    pure = [[] for _ in names]
    mixtures = []
    for index, number in enumerate(numbers):
        spectra = eem["data"][index]
        measurement = band_measurement(spectra, emission, excitation)
        if measurement is None:
            continue
        y, peaks = measurement
        recipe = recipes["data"][index]
        if np.count_nonzero(recipe) == 1:
            compound = np.flatnonzero(recipe)[0]
            pure[compound].append(y * peaks[:, None] / recipe[compound])
        else:
            mixtures.append((int(number), y, recipe / sum(recipe)))
    low = np.stack([np.min(series, axis=0) for series in pure], axis=-1)
    high = np.stack([np.max(series, axis=0) for series in pure], axis=-1)
    assert low.min() > 0 and np.all(high >= low)
    return names, [len(series) for series in pure], low, high, mixtures


def constraints(y, low, high):
    # Each lower bound on gate gain must be below every upper bound for that gate.
    intercept = (
        y[:, :, None, None] * low[:, None, :, :]
        - y[:, None, :, None] * high[:, :, None, :]
    )
    slope = low[:, None, :, :] + high[:, :, None, :]
    n = low.shape[-1]
    return intercept.reshape(-1, n), slope.reshape(-1, n)


def needed(c, offset, slope):
    return max(0.0, np.max((offset @ c) / (slope @ c)).item())


def solve(offset, slope, eps, objective):
    scale = np.min(slope.mean(axis=0)) / slope.mean(axis=0)
    A = (offset - eps * slope) * scale
    A /= np.maximum(np.max(abs(A), axis=1, keepdims=True), 1e-16)
    n = len(objective)
    cost = objective * scale
    if np.any(cost):
        cost = cost / max(abs(cost))
    solution = linprog(
        cost,
        A_ub=A,
        b_ub=np.zeros(len(A)),
        A_eq=scale.reshape(1, n),
        b_eq=[1.0],
        bounds=(0, None),
        options={"primal_feasibility_tolerance": 1e-9},
    )
    if solution.status == 2:
        return None
    if not solution.success:
        raise RuntimeError(solution.message)
    c = solution.x * scale
    assert needed(c, offset, slope) <= eps + 2e-8 and abs(c.sum() - 1) < 1e-8
    return c


def check_with_explicit_gains(y, low, high, eps, expected):
    # Independent formulation: for each excitation keep one inverse gain.
    gates, bands, n = low.shape
    gain = np.repeat(np.eye(gates), bands, axis=0)
    rows = np.vstack(
        [
            np.column_stack([-high.reshape(-1, n), gain * (y - eps).ravel()[:, None]]),
            np.column_stack([low.reshape(-1, n), -gain * (y + eps).ravel()[:, None]]),
        ]
    )
    fit = linprog(
        np.zeros(n + gates),
        A_ub=rows,
        b_ub=np.zeros(len(rows)),
        A_eq=[[*np.ones(n), *np.zeros(gates)]],
        b_eq=[1],
        bounds=(0, None),
    )
    assert fit.status in (0, 2) and fit.success == expected, (eps, fit.status)
    if fit.success:
        c, reciprocal = fit.x[:n], fit.x[n:]
        assert min(reciprocal) > 0
        assert np.all((low @ c) / reciprocal[:, None] <= y + eps + 1e-7)
        assert np.all((high @ c) / reciprocal[:, None] >= y - eps - 1e-7)


def examine(y, low, high, recipe):
    offset, slope = constraints(y, low, high)
    n = len(recipe)
    zero = np.zeros(n)
    truth = needed(recipe, offset, slope)
    lo, hi = 0.0, truth + 1e-9
    for _ in range(29):
        mid = (lo + hi) / 2
        if solve(offset, slope, mid, zero) is None:
            lo = mid
        else:
            hi = mid
    check_with_explicit_gains(y, low, high, hi + 1e-6, True)
    if lo > 1e-6:
        check_with_explicit_gains(y, low, high, lo - 1e-6, False)
    bounds = {}
    for eps in (0.01, 0.02, 0.05):
        if solve(offset, slope, eps, zero) is None:
            bounds[str(eps)] = None
            continue
        limits = []
        for i, target in enumerate(np.eye(n)):
            least = solve(offset, slope, eps, target)
            most = solve(offset, slope, eps, -target)
            limits.append([float(least[i]), float(most[i])])
        bounds[str(eps)] = limits
    # A second, direct calculation fits gate gains against all individual bands.
    gain_lo = np.maximum(y - truth - 1e-9, 0) / (high @ recipe)
    gain_hi = (y + truth + 1e-9) / (low @ recipe)
    assert np.all(gain_lo.max(axis=1) <= gain_hi.min(axis=1))
    return {"minimum_error_any": hi, "minimum_error_recipe": truth, "bounds": bounds}


def main():
    names, counts, low, high, mixtures = standards()
    selected = json.loads((RUN / "pilot.json").read_text())["selected"]
    rows = []
    for number, y, recipe in mixtures:
        row = {"number": number, "molar_fractions": recipe.tolist()}
        for label, ids in [("all", list(FULL)), ("fixed", selected)]:
            row[label] = examine(y[:, ids], low[:, ids], high[:, ids], recipe)
        assert (
            row["all"]["minimum_error_any"] + 1e-8 >= row["fixed"]["minimum_error_any"]
        )
        rows.append(row)
    out = {
        "status": "development",
        "compounds": names,
        "complete_standards": counts,
        "response_lo": low.tolist(),
        "response_hi": high.tolist(),
        "fixed_bands_zero_based": selected,
        "rows": rows,
    }
    (RUN / "composition.json").write_text(
        json.dumps(out, indent=2, allow_nan=False) + "\n"
    )
    for label in ("all", "fixed"):
        for eps in (0.01, 0.02, 0.05):
            fits = sum(row[label]["minimum_error_any"] <= eps for row in rows)
            truth = sum(row[label]["minimum_error_recipe"] <= eps for row in rows)
            print(label, eps, fits, truth)


if __name__ == "__main__":
    main()
