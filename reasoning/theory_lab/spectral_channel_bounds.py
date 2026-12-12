"""Identified fractions of detected band mass under bounded relative spectral response."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import hashlib
import itertools
import json

import numpy as np
from scipy.optimize import linprog
from scipy.stats import beta

from theory_lab.emission_lineshapes import PDF, ASSET, OUT as PREVIOUS, pymupdf

OUT = PREVIOUS.parent / "spectral-channel-bounds"
BINS = np.array([-20.0, -10.0, -4.0, 4.0, 12.0, 24.0, 50.0])


def fractions(p, q, k):
    ratio = q / p
    m = np.min(ratio)
    main = np.minimum(q, k * m * p)
    lower = np.maximum(0, q - main).sum()
    return float(lower), main


def lp_lower(p, q, k):
    """Independent formulation, no auxiliary scale or minimum-ratio calculation."""
    n = len(p)
    inequalities = []
    for i, j in itertools.permutations(range(n), 2):
        row = np.zeros(n)
        row[i], row[j] = p[j], -k * p[i]
        inequalities.append(row)
    fit = linprog(
        -np.ones(n),
        A_ub=inequalities,
        b_ub=np.zeros(len(inequalities)),
        bounds=[(0, v) for v in q],
        method="highs",
    )
    if not fit.success:
        raise RuntimeError(fit.message)
    return max(0.0, 1 + fit.fun)


def confidence_box(counts, alpha):
    """Two histograms each with d coordinates. Union probability of failure ≤ alpha."""
    counts = np.asarray(counts)
    n = counts.sum()
    t = alpha / (4 * len(counts))
    lo = beta.ppf(t, np.maximum(counts, 1), n - counts + 1)
    hi = beta.ppf(1 - t, counts + 1, np.maximum(n - counts, 1))
    return np.where(counts > 0, lo, 0), np.where(counts < n, hi, 1)


def box_lower(pbox, qbox, k):
    pl, ph = pbox
    ql, qh = qbox
    valid = pl > 0
    if not np.any(valid):
        return 0.0
    upper_m = np.min(qh[valid] / pl[valid])
    upper_main = k * upper_m * ph
    return max(
        0.0, 1 - np.minimum(qh, upper_main).sum(), np.maximum(0, ql - upper_main).sum()
    )


def two_mixtures(pbox, qbox):
    pl, ph = pbox
    ql, qh = qbox

    def extension(upper, other_lower):
        difference = other_lower - upper
        valid = difference > 0
        return np.min(upper[valid] / difference[valid]) if np.any(valid) else np.inf

    a, b = extension(ph, ql), extension(qh, pl)
    tv = max(np.maximum(0, ql - ph).sum(), np.maximum(0, pl - qh).sum())
    return max(1 / (1 + a + b), tv)


def grouping(p, q, k):
    ratio = q / p
    lowest = int(np.argmin(ratio))
    high = np.flatnonzero(ratio > k * ratio[lowest]).tolist()
    rest = [j for j in range(len(p)) if j != lowest and j not in high]
    groups = [g for g in [[lowest], high, rest] if g]
    subset = lambda a: np.array([sum(a[g]) for g in groups])
    assert abs(fractions(subset(p), subset(q), k)[0] - fractions(p, q, k)[0]) < 1e-12
    return groups


def predictions():
    public = OUT / "blind/public.json"
    assert (
        hashlib.sha256(public.read_bytes()).hexdigest()
        == "86f633b6913b501524555105baafef2150f7b4d0033880f081a57e3033f6bef9"
    )
    results = []
    for c in json.loads(public.read_bytes()):
        k = c["kappa"]
        # The finite-count estimator only sees observed counts and the optical bound.
        cp, cq = (np.asarray(c[n]) for n in ("reference_counts", "device_counts"))
        lower95 = box_lower(confidence_box(cp, 0.05), confidence_box(cq, 0.05), k)
        pp, qq = cp / cp.sum(), cq / cq.sum()
        plug = fractions(pp, qq, k)[0] if np.all(pp > 0) else None
        p, q = (np.asarray(c[n]) for n in ("p", "q"))
        assert (
            np.all(p > 0)
            and np.all(q >= 0)
            and abs(sum(p) - 1) < 1e-10
            and abs(sum(q) - 1) < 1e-10
        )
        exact, main = fractions(p, q, k)
        opt = lp_lower(p, q, k)
        assert abs(exact - opt) < 1e-7
        assert np.all(q >= main - 1e-13) and (
            max(main / p) <= k * min(main / p) + 1e-12
        )
        D = (np.sqrt(k) - 1) / (np.sqrt(k) + 1)
        tvbound = max(0, (np.sum(abs(q - p)) * 0.5 - D) / (1 - D))
        assert exact >= tvbound - 1e-12
        results.append(
            dict(
                id=c["id"],
                lo_exact=exact,
                lo_count95=lower95,
                lo_plugin=plug,
                hi=1.0,
                tv_lower=tvbound,
                lp_lower=opt,
                groups=grouping(p, q, k),
            )
        )
    blob = (json.dumps(results, indent=2, allow_nan=False) + "\n").encode()
    path = OUT / "predictions.json"
    if path.exists() and path.read_bytes() != blob:
        raise ValueError("Predictions already frozen with a different value")
    if not path.exists():
        with path.open("xb") as f:
            f.write(blob)
    return hashlib.sha256(blob).hexdigest()


def load_trace(page, trace, left, right, zero, one):
    paths = page.get_drawings()
    items = paths[trace]["items"]
    xy = np.array([items[0][1], *(i[-1] for i in items)])
    x0, x1 = paths[left]["rect"].x0, paths[right]["rect"].x0
    y0, y1 = paths[zero]["rect"].y0, paths[one]["rect"].y0
    w = 400 + 200 * (xy[:, 0] - x0) / (x1 - x0)
    y = (xy[:, 1] - y0) / (y1 - y0)
    keep = (w >= 400) & (w <= 600)
    assert np.all(np.diff(w[keep]) > 0)
    return w[keep], y[keep] / y[keep].max()


def raw_bands(trace, edges, shift_range, read_error):
    """Exact sliding trapezoid areas for the piecewise-linear central trace."""
    x, y = trace
    slopes = np.diff(y) / np.diff(x)
    integral = np.r_[0, np.cumsum(np.diff(x) * (y[:-1] + y[1:]) / 2)]

    def primitive(t):
        j = np.searchsorted(x, t, side="right") - 1
        dx = t - x[j]
        return integral[j] + dx * (y[j] + 0.5 * slopes[j] * dx)

    assert x[0] < edges[0] - shift_range and x[-1] > edges[-1] + shift_range
    mass = np.diff(primitive(edges))
    lows, highs = [], []
    for a, b in zip(edges, edges[1:]):
        knots = np.unique(
            np.clip(
                np.r_[x - a, x - b, -shift_range, shift_range],
                -shift_range,
                shift_range,
            )
        )
        deriv = np.interp(b + knots, x, y) - np.interp(a + knots, x, y)
        flip = deriv[1:] * deriv[:-1] < 0
        roots = (
            knots[:-1][flip]
            - (deriv[:-1][flip] * np.diff(knots)[flip]) / np.diff(deriv)[flip]
        )
        offsets = np.r_[knots, roots]
        area = primitive(b + offsets) - primitive(a + offsets)
        lows.append(max(0.0, min(area) - read_error * (b - a)))
        highs.append(max(area) + read_error * (b - a))
    lo, hi = np.array(lows), np.array(highs)
    return mass, lo, hi


def band_areas(trace, edges, shift_range, read_error):
    mass, lo, hi = raw_bands(trace, edges, shift_range, read_error)
    return mass / mass.sum(), (lo / (lo + hi.sum() - hi), hi / (hi + lo.sum() - lo))


def read_traces():
    assert hashlib.sha256(PDF.read_bytes()).hexdigest() == ASSET
    with pymupdf.open(PDF) as doc:
        traces = {}
        for key, page, t, axes in [
            ("Mes_P", 4, 70, (61, 57, 66, 62)),
            ("Mes_D3", 6, 37, (6, 1, 23, 18)),
            ("Mes_D2", 5, 106, (75, 70, 92, 87)),
            ("M_P", 4, 17, (9, 5, 14, 10)),
            ("M_D1", 5, 107, (75, 70, 92, 87)),
            ("M_77", 4, 16, (9, 5, 14, 10)),
            ("M_late", 4, 18, (9, 5, 14, 10)),
            ("Mes_77", 4, 68, (61, 57, 66, 62)),
            ("Mes_late", 4, 69, (61, 57, 66, 62)),
        ]:
            traces[key] = load_trace(doc[page], t, *axes)
    return traces


def experiments():
    traces = read_traces()
    scenarios = {}
    for first, second, origin in [
        ("Mes_P", "Mes_D3", None),
        ("Mes_D2", "Mes_D3", None),
        ("M_P", "M_D1", None),
        ("Mes_77", "Mes_late", 464.0),
        ("M_77", "M_late", 475.0),
    ]:

        def observation(name):
            x, y = traces[name]
            center = x[np.argmax(y)] if origin is None else origin
            return band_areas((x, y), center + BINS, 1.0, 0.005)

        p, pb = observation(first)
        q, qb = observation(second)
        ratio = q / p
        entry = dict(
            p=p.tolist(),
            q=q.tolist(),
            k_no_extra=max(ratio) / min(ratio),
            k_no_extra_lower=max(1.0, max(qb[0] / pb[1]) / min(qb[1] / pb[0])),
            difference=two_mixtures((p, p), (q, q)),
            difference_lower=two_mixtures(pb, qb),
        )
        entry["optical"] = {
            str(k): dict(
                lower=fractions(p, q, k)[0],
                read_lower=box_lower(pb, qb, k),
                groups=grouping(p, q, k),
            )
            for k in (1.0, 1.1, 1.25, 1.5, 2.0)
        }
        scenarios[first + "/" + second] = entry
    return scenarios


if __name__ == "__main__":
    print("prediction SHA-256", predictions())
    (OUT / "device-results.json").write_text(
        json.dumps(experiments(), indent=2, allow_nan=False) + "\n"
    )
