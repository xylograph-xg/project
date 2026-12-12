"""Recompute the fixed four gates from the Cambridge matrix. All times below are ns."""
import hashlib
import io
import itertools
import json
import platform
import zipfile
from research_paths import RESEARCH

import numpy as np
import scipy
from numpy.lib.stride_tricks import sliding_window_view
from scipy.optimize import linprog

BASE = RESEARCH / "projective-gate-kinetics"
HERE = BASE / "noon"
TIMES = np.array([200, 300, 500, 700])
CENTERS = np.array([375.7348633, 313.5424805])
SIGNS = np.array([1, -1, 1, -1])
WINDOWS = {"original": (-500, -80), "early": (-500, -290), "late": (-290, -80),
           "extended": (-540, -20), "median": (-500, -80)}
BANDWIDTHS = [.5, 1, 1.5, 2, 2.5, 3, 4, 6, 8]


def read_matrix():
    with zipfile.ZipFile(BASE / "sources/cambridge.zip") as z:
        member = next(n for n in z.namelist() if n.startswith("TADF") and "FigS1" in n and "4CzIPN" in n)
        raw = z.read(member)
    m = np.loadtxt(io.BytesIO(raw))
    t = np.rint(1000 * m[0, 1:]).astype(int)
    assert np.all(np.diff(t) == 1)
    return m[1:, 0], t, m[1:, 1:], member, hashlib.sha256(raw).hexdigest()


def extract(fields, t, matrix, width, window, subset=None):
    indices = [np.flatnonzero(abs(fields - c) <= width) for c in CENTERS]
    if subset is not None:
        indices = [i[subset::2] for i in indices]
    left, right = WINDOWS[window]
    pre = (t >= left) & (t < right)
    traces = []
    for idx, sign in zip(indices, [1, -1]):
        y = matrix[idx]
        offset = (np.median if window == "median" else np.mean)(y[:, pre], axis=1)
        traces.append(sign * (y - offset[:, None]).mean(axis=0))
    means = sliding_window_view(np.array(traces), 80, axis=1).mean(axis=-1)
    at = lambda starts: means[:, np.array(starts) - t[0]]
    noise = at(np.arange(-500, -100, 80))
    return at(TIMES - 40), abs(noise).max(axis=1), at(np.arange(-500, -159)), indices, means, noise


def cross(r):
    return (r[2] - r[0]) * (r[3] - r[1]) / ((r[1] - r[0]) * (r[3] - r[2]))


def ratio_box(y, err):
    a, b = y
    ea, eb = err
    if min(b - eb) <= 0:
        return None
    bounds = np.array([(a + i * ea) / (b + j * eb) for i, j in itertools.product([-1, 1], repeat=2)])
    return bounds.min(0), bounds.max(0)


def certificate(box):
    if box is None:
        return False, None, "denominator"
    lo, hi = box
    if max(lo) <= min(hi):
        return False, None, "constant possible"
    cap = None
    reasons = []
    for l, h in [(lo, hi), (-hi, -lo)]:
        if any(np.maximum.accumulate(l) > h):
            reasons.append("turn")
            continue
        r = np.where(SIGNS == 1, h, l)
        if r[1] <= r[0] or r[3] <= r[2]:
            return False, None, "outer pair overlaps"
        cap = float(cross(r))
        if cap >= 6:
            return False, cap, "cross feasible"
        reasons.append("cross")
    return True, cap, ",".join(reasons)


def critical(y, err):
    reject = lambda s: certificate(ratio_box(y, s * err))[0]
    if not reject(0):
        return 0.
    lo, hi = 0., 1.
    while reject(hi):
        hi *= 2
    for _ in range(48):
        mid = (lo + hi) / 2
        if reject(mid):
            lo = mid
        else:
            hi = mid
    return hi


def finite_witness(box):
    """At fixed gap solve four ratio strips for a Mobius map with positive denominator."""
    if box is None:
        return None
    l, h = box
    for gap in [1., .1, .01, 2., 5., 10., 20., 40.]:
        z = np.expm1(-gap * (TIMES - TIMES[0]) * .001)
        z /= z[-1]
        # denominator equals 1 at the first gate; affine in z so endpoints suffice.
        upper = np.stack([np.ones(4), z, -h*z], axis=1)
        lower = np.stack([-np.ones(4), -z, l*z], axis=1)
        fit = linprog([0., 0., 0.], A_ub=np.vstack([upper, lower]), b_ub=np.r_[h, -l],
                      bounds=[(None, None), (None, None), (-1+1e-5, None)], method="highs")
        if fit.success:
            a, b, d = fit.x
            r = (a+b*z)/(1+d*z)
            if np.all((r >= l-1e-9) & (r <= h+1e-9)):
                return dict(gap_per_us=gap, coefficients=fit.x.tolist(), ratios=r.tolist())
    return None


def row(y, err):
    box = ratio_box(y, err)
    reject, cap, why = certificate(box)
    return dict(error=err.tolist(), critical=critical(y, err), reject=reject, cap=cap,
                reason=why, witness=None if reject else finite_witness(box))


def main():
    fields, t, m, member, digest = read_matrix()
    original_y, original_e, *_ = extract(fields, t, m, 2, "original")
    rows = []
    for width, window in itertools.product(BANDWIDTHS, WINDOWS):
        y, e, rolled, idx, _, _ = extract(fields, t, m, width, window)
        for rule, error in [("five", e), ("rolling", abs(rolled).max(1))]:
            rows.append(dict(width=width, window=window, rule=rule, counts=[len(i) for i in idx],
                             signal=y.tolist(), fixed_error_critical=critical(y, original_e),
                             fixed_signal_critical=critical(original_y, error), **row(y, error)))
    y, e, rolled, idx, means, noise = extract(fields, t, m, 2, "original")
    old = json.loads((BASE / "quartet-check.json").read_bytes())
    splits = []
    for half in [None, 0, 1]:
        signals, err, _, _, _, _ = extract(fields, t, m, 2, "original", half)
        r = row(signals, err)
        prior = next(i for i in old if i["width_ns"] == 80 and i["shift_ns"] == 0 and i["subset"] == ("all" if half is None else half))
        assert np.allclose(ratio_box(signals, err), prior["limits"], rtol=0, atol=1e-10)
        assert r["reject"] == prior["reject"]
        splits.append(dict(subset=half, fixed_error_critical=critical(signals, e),
                           fixed_signal_critical=critical(y, err), **r))
    # How often does shifting the *same five-gate* noise ruler change the call?
    phases = []
    for start in range(-540, -419):  # all 5 x 80 ns gates end at or before -20 ns
        errs = abs(means[:, start - t[0] + np.arange(5)*80]).max(axis=1)
        phases.append(dict(start_ns=start, **row(y, errs)))
    # Estimate lag structure descriptively, retaining paired raw field bands.
    starts = np.arange(-540, -79)
    pre = means[:, starts - t[0]]
    lags = {}
    for lag in [0, 100, 200, 300, 400, 500]:
        n = pre.shape[1]-lag
        if n < 2:
            lags[lag] = None
            continue
        first, second = pre[:, :n], pre[:, lag:lag+n]
        lags[lag] = dict(overlapping_pairs=n, pearson=np.corrcoef(first, second)[:2, 2:].tolist())
    s = critical(y, e)
    results = dict(member=member, sha256=digest, shape=list(m.shape), python=platform.python_version(),
                   numpy=np.__version__, scipy=scipy.__version__, centers=CENTERS.tolist(),
                   baseline=y.tolist(), field_points=[fields[i].tolist() for i in idx],
                   baseline_gates=noise.tolist(), critical_absolute=(s*e).tolist(),
                   finite_witness_at_scale=s+.001, finite_witness=finite_witness(ratio_box(y, (s+.001)*e)),
                   lag_descriptives=lags, phase=phases, split=splits, scenarios=rows)
    assert results["finite_witness"]
    (HERE / "sensitivity.json").write_text(json.dumps(results, indent=2, allow_nan=False)+"\n")


if __name__ == "__main__":
    main()
