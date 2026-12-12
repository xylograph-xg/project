"""Recover a relative gain from spectral additivity of two exposures and their union."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json
import zipfile

import numpy as np
from theory_lab.observable_consistency.gates import DATA, OUT
from theory_lab.observable_consistency.modes import absolute_rates, recover
from scipy.optimize import linprog


def ratios(signals, errors, radius):
    # With h=1/beta and k=alpha/beta the inequalities are linear in h,k.
    # Bounds are infima/suprema; a missing interval indicates incompatible spectra.
    u, v, w = signals
    eu, ev, ew = np.asarray(errors) * radius
    A = np.vstack(
        [np.column_stack([w - ew, -u - eu]), np.column_stack([-w - ew, u - eu])]
    )
    rhs = np.r_[v + ev, -v + ev]
    limits = []
    for sign in (1.0, -1.0):
        opt = linprog([0.0, sign], A_ub=A, b_ub=rhs, bounds=(0, None))
        if opt.status == 2:
            return None
        if opt.status == 3 and sign < 0:
            limits.append(None)
        elif opt.success:
            limits.append(float(opt.x[1]))
        else:
            raise RuntimeError(opt.message)
    return limits


def critical_radius(signals, errors, k):
    u, v, w = signals
    eu, ev, ew = errors

    # Test h>=0 by direct intersection of scalar half-lines; avoid dividing by w.
    def reaches(eps):
        lhs = np.r_[w - eps * ew, -w - eps * ew]
        rhs = np.r_[k * u + v + eps * (k * eu + ev), -k * u - v + eps * (k * eu + ev)]
        zero = lhs == 0
        if np.any(rhs[zero] < 0):
            return False
        lo = max(0.0, np.max(rhs[lhs < 0] / lhs[lhs < 0], initial=-np.inf))
        hi = np.min(rhs[lhs > 0] / lhs[lhs > 0], initial=np.inf)
        return lo <= hi

    lo, hi = 0.0, 1.0
    while not reaches(hi):
        hi *= 2
    for _ in range(45):
        mid = (lo + hi) / 2
        if reaches(mid):
            hi = mid
        else:
            lo = mid
    return hi


def pooled_data(sample):
    with zipfile.ZipFile(DATA / "sources/cambridge.zip") as archive:
        path = next(
            m
            for m in archive.namelist()
            if m.startswith("TADF") and sample in m and "FigS1" in m
        )
        with archive.open(path) as stream:
            raw = np.loadtxt(stream)
    field = raw[1:, 0]
    t = np.rint(raw[0, 1:] * 1000).astype(int)
    assert np.all(np.diff(t) == 1)
    labels = np.searchsorted(
        np.linspace(min(field), max(field), 17)[1:-1], field, side="right"
    )
    pooled = np.stack([raw[1:, 1:][labels == i].mean(0) for i in range(16)])
    pooled -= pooled[:, (t >= -500) & (t < -80)].mean(1)[:, None]
    return pooled, t


def empirical(sample):
    pooled, t = pooled_data(sample)

    def gate(start, width):
        return pooled[:, (t >= start) & (t < start + width)].mean(1)

    def blank(width):
        windows = np.lib.stride_tricks.sliding_window_view(
            pooled[:, (t >= -500) & (t < -80)], width, axis=1
        )
        return np.max(abs(windows.mean(-1)), axis=1)

    u, v, w = 0.7 * gate(160, 80), 1.4 * gate(240, 80), 1.6 * gate(160, 160)
    normals = np.column_stack([u / np.linalg.norm(u), v / np.linalg.norm(v)])
    a, b = np.linalg.lstsq(np.column_stack([u, v]), w, rcond=None)[0]
    assert max(abs(w - a * u - b * v)) < 1e-8 and abs(a / b - 2) < 1e-10
    errors = np.array([0.7 * blank(80), 1.4 * blank(80), 1.6 * blank(160)])
    results = {str(eps): ratios((u, v, w), errors, eps) for eps in (0.1, 0.3, 1.0)}
    scale = min(critical_radius((u, v, w), errors, k) for k in (2 / 1.1, 2 * 1.1))
    low, high = ratios((u, v, w), errors, scale)
    assert min(abs(low - 2 / 1.1), abs(high - 2 * 1.1)) < 1e-6
    return {
        "central_gain_ratio": float(a / b),
        "oriented_angle_deg": float(
            np.degrees(np.arccos(normals[:, 0] @ normals[:, 1]))
        ),
        "factor_1_10_boundary": scale,
        "ranges": results,
        "spectra": [z.tolist() for z in (u, v, w)],
        "blank_halfwidths": errors.tolist(),
    }


def synthetic():
    rng = np.random.default_rng(20261201)
    results = []
    for m in range(2, 6):
        q = np.linspace(0.2, 0.85, m)
        x = (np.eye(m) + rng.normal(0, 0.05, (m, m))) @ (q[:, None] ** np.arange(m + 3))
        gain = rng.uniform(0.2, 3, m + 3)
        observed = x * gain
        step, _ = recover(observed[:, : m + 2])
        union = 1.7 * (x[:, 0] + x[:, 1])
        a, b = np.linalg.lstsq(observed[:, :2], union, rcond=None)[0]
        ratio = a / b
        absolute = absolute_rates(
            step, observed[:, 0], observed[:, 1], 1, 1.0, (ratio, ratio)
        )
        error = float(max(abs(absolute[:, 0] + np.log(q[::-1]))))
        assert np.isclose(ratio, gain[1] / gain[0]) and error < 1e-8
        results.append(
            {"m": m, "gain_ratio": float(ratio), "absolute_rate_max_error": error}
        )
    return results


if __name__ == "__main__":
    result = {
        "synthetic": synthetic(),
        "development": {name: empirical(name) for name in ("4CzIPN", "2CzPN")},
    }
    (OUT / "union-gate.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n"
    )
    for name, r in result["development"].items():
        print(name, r["oriented_angle_deg"], r["factor_1_10_boundary"], r["ranges"])
