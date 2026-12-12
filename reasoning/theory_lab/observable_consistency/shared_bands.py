"""Joint gain and shared exponential-coordinate fit of signed multiband observations."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json

import numpy as np
from theory_lab.observable_consistency.background import dependence
from theory_lab.observable_consistency.bf2 import RUN
from scipy.optimize import linprog, minimize_scalar


def fit(times, x, gap, eps):
    channels, n = x.shape
    z = np.expm1(-gap * (times - times[0])) / np.expm1(-gap * (times[-1] - times[0]))
    basis = np.column_stack([1 - z, z])
    spectral = np.kron(np.eye(channels), basis)
    inverse_gain = np.tile(np.eye(n), (channels, 1))
    lower = x.ravel() - eps
    upper = x.ravel() + eps
    A = np.vstack(
        [
            np.column_stack(
                [spectral, -inverse_gain * upper[:, None], np.zeros(len(lower))]
            ),
            np.column_stack(
                [-spectral, inverse_gain * lower[:, None], np.zeros(len(lower))]
            ),
            np.column_stack([np.zeros((n, 2 * channels)), -np.eye(n), np.ones(n)]),
        ]
    )
    cost = np.r_[np.zeros(2 * channels + n), -1.0]
    equality = np.r_[np.zeros(2 * channels), np.ones(n), 0.0]
    sol = linprog(
        cost,
        A_ub=A,
        b_ub=np.zeros(len(A)),
        A_eq=[equality],
        b_eq=[n],
        bounds=[(None, None)] * (2 * channels) + [(0, None)] * (n + 1),
    )
    # This routine only supplies forward witnesses. Solver uncertainty cannot
    # be used to declare a gap impossible. The independent plane gives the lower bound.
    if not sol.success:
        return None
    h = sol.x[2 * channels : -1]
    if min(h) < 1e-5:
        return None
    coefficients = sol.x[: 2 * channels].reshape(channels, 2)
    prediction = coefficients @ basis.T / h
    error = np.max(abs(x - prediction))
    if error > eps + 1e-7:
        return None
    return {
        "gap_per_ps": float(gap),
        "endpoint_coefficients": coefficients.tolist(),
        "inverse_gain": h.tolist(),
        "actual_error": float(error),
        "prediction": prediction.tolist(),
    }


def witness(times, x, gap):
    lo, hi = 0.0, 0.5
    for _ in range(21):
        mid = (lo + hi) / 2
        if fit(times, x, gap, mid) is None:
            lo = mid
        else:
            hi = mid
    return fit(times, x, gap, hi + 1e-6)


def main():
    source = json.loads((RUN / "time-traces.json").read_text())
    t = np.array(source["time_ps"])
    x = np.array([[r["value"] for r in row] for row in source["traces"].values()])
    peaks = np.max(abs(x), axis=1)
    x /= peaks[:, None]
    plane, w = dependence(x.T, np.empty((3, 0)))
    marginal = [fit(t, x[[0, k]], 0.01, 0.05) for k in (1, 2)]
    assert all(marginal) and plane > 0.05
    plane_model = x - np.outer(np.sign(w), w @ x)
    assert (
        max(abs(w @ plane_model)) < 1e-9
        and abs(np.max(abs(x - plane_model)) - plane) < 1e-10
    )
    guesses = np.geomspace(0.00001, 0.1, 25)
    results = [witness(t, x, g) for g in guesses]
    best = min((r for r in results if r), key=lambda r: r["actual_error"])
    i = list(guesses).index(best["gap_per_ps"])
    if 0 < i < len(guesses) - 1:

        def cost(g):
            r = witness(t, x, g)
            return r["actual_error"] if r else 1.0

        optimum = minimize_scalar(
            cost,
            bounds=(guesses[i - 1], guesses[i + 1]),
            method="bounded",
            options={"xatol": 1e-9},
        )
        r = witness(t, x, optimum.x)
        if r and r["actual_error"] < best["actual_error"]:
            best = r
    assert plane <= best["actual_error"] + 1e-8
    report = {
        "peak_units": peaks.tolist(),
        "signed_plane_threshold": plane,
        "plane_normal": w.tolist(),
        "attaining_plane": plane_model.tolist(),
        "marginal_5pct_same_gap": marginal,
        "joint_witness": best,
    }
    (RUN / "shared-bands.json").write_text(
        json.dumps(report, indent=2, allow_nan=False) + "\n"
    )
    print(plane, best["actual_error"], best["gap_per_ps"])


if __name__ == "__main__":
    main()
