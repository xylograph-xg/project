"""Reconstruct one common projective step from equally spaced multiband gates."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json
import zipfile

import numpy as np
from theory_lab.observable_consistency.gates import DATA, OUT


def unit_columns(x):
    return x / np.linalg.norm(x, axis=0)


def recover(x):
    m = x.shape[0]
    assert x.shape[1] == m + 2
    x = unit_columns(x)
    first, second = x[:, :m], x[:, 1 : m + 1]
    u = np.linalg.solve(first, x[:, m])
    v = np.linalg.solve(second, x[:, m + 1])
    weights = v / u
    transform = np.linalg.solve(first.T, (second * weights).T).T
    return transform, weights


def independent_step(x):
    m = x.shape[0]
    rows = []
    for u, v in zip(unit_columns(x[:, :-1]).T, unit_columns(x[:, 1:]).T):
        orth = np.eye(m) - np.outer(v, v)
        rows.append(np.kron(u[None, :], orth))
    _, _, right = np.linalg.svd(np.vstack(rows))
    return right[-1].reshape((m, m), order="F")


def gaps(step):
    roots = np.linalg.eigvals(step)
    if any(abs(roots.imag) > 1e-9) or min(roots.real) <= 0:
        return None
    ordered = np.sort(roots.real)
    if np.any(np.diff(ordered) <= 64 * np.finfo(float).eps * ordered[-1]):
        return None
    return -np.log(ordered[::-1] / ordered[-1])


def arbitrary_factors(x, factors):
    """Fit m+1 oriented snapshots with any proposed positive distinct decay factors."""
    m = x.shape[0]
    powers = factors[:, None] ** np.arange(m + 1)
    alpha = np.linalg.solve(x[:, :m], x[:, m])
    coeff = np.linalg.solve(powers[:, :m], powers[:, m])
    scale = alpha / coeff
    assert min(scale) > 0
    spectra = np.linalg.solve(powers[:, :m].T, (x[:, :m] * scale).T).T
    return np.max(abs(unit_columns(spectra @ powers) - unit_columns(x)))


def absolute_rates(step, x_a, x_b, steps, gate_spacing, gain_bounds):
    """Assume two calibrated gains, fixed signed readout, and an admissible step."""
    offsets = gaps(step)
    assert offsets is not None and 0 < gain_bounds[0] <= gain_bounds[1]
    representative = step / max(np.linalg.eigvals(step).real)
    predicted = np.linalg.matrix_power(representative, steps) @ x_a
    scale = x_b @ predicted / (predicted @ predicted)
    assert scale > 0 and np.allclose(scale * predicted, x_b)
    reference = np.log(np.asarray(gain_bounds) / scale) / (steps * gate_spacing)
    return offsets[:, None] / gate_spacing + reference


def synthetic():
    rng = np.random.default_rng(2026120119)
    records = []
    for m in [2, 3, 4, 5]:
        factors = np.linspace(0.15, 0.9, m)
        mix = np.eye(m) + rng.uniform(0, 0.15, (m, m))
        gain = rng.uniform(0.2, 3, m + 4)
        x = (mix @ (factors[:, None] ** np.arange(m + 4))) * gain
        step, w = recover(x[:, : m + 2])
        gap = gaps(step)
        expected = -np.log(factors[::-1] / max(factors))
        assert min(w) > 0 and gap is not None
        rays = unit_columns(step @ x[:, m + 1 : -1])
        independent = independent_step(x[:, : m + 2])
        angle = abs(np.vdot(step, independent)) / (
            np.linalg.norm(step) * np.linalg.norm(independent)
        )
        record = {
            "m": m,
            "gap_max_error": float(max(abs(gap - expected))),
            "predicted_ray_max_error": float(
                np.max(abs(rays - unit_columns(x[:, m + 2 :])))
            ),
            "direct_linear_solve_cosine": float(angle),
            "short_frame_error": float(
                arbitrary_factors(x[:, : m + 1], np.linspace(0.03, 0.79, m))
            ),
        }
        assert record["gap_max_error"] < 1e-8 and record["short_frame_error"] < 1e-8
        assert angle > 1 - 1e-9 and record["predicted_ray_max_error"] < 1e-9
        a, b = 1, m + 2
        gamma = gain[b] / gain[a]
        interval = absolute_rates(
            step, x[:, a], x[:, b], b - a, 1.0, (gamma / 1.05, gamma * 1.05)
        )
        truth = -np.log(factors[::-1])
        halfwidth = np.log(1.05) / (b - a)
        assert np.allclose(interval, truth[:, None] + np.array([-halfwidth, halfwidth]))
        record["absolute_rate_max_center_error"] = float(
            max(abs(interval.mean(1) - truth))
        )
        record["common_calibration_halfwidth"] = float(halfwidth)
        records.append(record)
    return records


def empirical(sample):
    with zipfile.ZipFile(DATA / "sources/cambridge.zip") as z:
        member = next(
            k
            for k in z.namelist()
            if k.startswith("TADF") and "FigS1" in k and sample in k
        )
        with z.open(member) as f:
            matrix = np.loadtxt(f)
    t = np.rint(1000 * matrix[0, 1:]).astype(int)
    assert np.all(np.diff(t) == 1)
    field, signal = matrix[1:, 0], matrix[1:, 1:]
    signal = signal - signal[:, (t >= -500) & (t < -80)].mean(1)[:, None]
    bins = np.linspace(field.min(), field.max(), 17)
    labels = np.searchsorted(bins[1:-1], field, side="right")
    traces = np.stack([signal[labels == i].mean(0) for i in range(16)])
    means = np.lib.stride_tricks.sliding_window_view(traces, 80, axis=1).mean(-1)
    errors = np.max(abs(means[:, np.arange(-500, -100, 80) - t[0]]), axis=1)
    centers = np.arange(200, 701, 100)
    x = means[:, centers - 40 - t[0]] / errors[:, None]
    train = x[:, :5]
    u, s, v = np.linalg.svd(train, full_matrices=False)
    rank2 = (u[:, :2] * s[:2]) @ v[:2]
    rank2_peak = float(np.max(abs(rank2 - train)))
    # Compare two- and three-dimensional distance to the measured sixth ray.
    readings = u[:, :3].T @ x
    step, weights = recover(readings[:, :5])
    prediction = u[:, :3] @ step @ readings[:, 4]
    cosine = float(
        prediction @ x[:, 5] / (np.linalg.norm(prediction) * np.linalg.norm(x[:, 5]))
    )
    central = gaps(step)
    return {
        "sample": sample,
        "centers_ns": centers.tolist(),
        "field_edges_mT": bins.tolist(),
        "channel_errors": errors.tolist(),
        "training_singular_values": s.tolist(),
        "rank2_min_rms": float(np.linalg.norm(s[2:]) / np.sqrt(train.size)),
        "rank2_svd_max_abs": rank2_peak,
        "frame_condition": float(np.linalg.cond(unit_columns(readings[:, :3]))),
        "positive_steps": bool(min(weights) > 0),
        "eigenvalues": [
            [float(z.real), float(z.imag)] for z in np.linalg.eigvals(step)
        ],
        "central_gap_per_us": None
        if central is None or min(weights) <= 0
        else (central / 0.1).tolist(),
        "holdout_oriented_angle_deg": float(
            np.degrees(np.arccos(np.clip(cosine, -1, 1)))
        ),
        "raw_whitened": x.tolist(),
    }


if __name__ == "__main__":
    records = {
        "noiseless": synthetic(),
        "development": [empirical(name) for name in ["2CzPN", "4CzIPN"]],
    }
    (OUT / "modes.json").write_text(
        json.dumps(records, indent=2, allow_nan=False) + "\n"
    )
