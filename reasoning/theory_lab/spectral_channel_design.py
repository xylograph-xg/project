"""Check raw band uncertainties, common shifts, and pilot-designed spectral masks."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import itertools
import json
import numpy as np
from scipy.optimize import linprog
from scipy.stats import beta

from theory_lab.spectral_channel_bounds import (
    BINS,
    OUT,
    fractions,
    grouping,
    raw_bands,
    read_traces,
)


def box_envelope(pl, ph, ql, qh, k):
    # Supports broadcasting over boxes of two independent wavelength offsets.
    m = np.min(
        np.divide(
            qh,
            pl,
            out=np.full(np.broadcast_shapes(qh.shape, pl.shape), np.inf),
            where=pl > 0,
        ),
        axis=-1,
        keepdims=True,
    )
    # A band absent from every admissible reference cannot contribute primary mass.
    cap = np.zeros(np.broadcast_shapes(m.shape, ph.shape))
    np.multiply(k * m, ph, out=cap, where=ph > 0)
    primary = np.minimum(cap, qh).sum(axis=-1)
    missing = np.maximum(ql - cap, 0).sum(axis=-1)
    return missing / (primary + missing)


def fractional_lp(pl, ph, ql, qh, k):
    # Variables: a/Y, y/Y, 1/Y, b/Y, with sum(y/Y)=1.
    n = len(pl)
    A = []
    for i in range(n):

        def row():
            return np.zeros(2 * n + 2)

        r = row()
        r[i] = 1
        r[n + i] = -1
        A.append(r)
        r = row()
        r[i] = -1
        r[-1] = pl[i]
        A.append(r)
        r = row()
        r[i] = 1
        r[-1] = -k * ph[i]
        A.append(r)
        r = row()
        r[n + i] = -1
        r[-2] = ql[i]
        A.append(r)
        r = row()
        r[n + i] = 1
        r[-2] = -qh[i]
        A.append(r)
    equality = np.r_[np.zeros(n), np.ones(n), 0, 0][None, :]
    fit = linprog(
        np.r_[-np.ones(n), np.zeros(n + 2)],
        A_ub=A,
        b_ub=np.zeros(len(A)),
        A_eq=equality,
        b_eq=[1],
        bounds=(0, None),
        method="highs",
    )
    if not fit.success:
        raise ValueError(fit.message)
    return 1 + fit.fun


def nonnegative_envelope(trace, offset):
    """Insert each zero crossing before clipping the piecewise-linear trace."""
    x, y = trace
    y = y + offset
    crossing = np.flatnonzero(y[:-1] * y[1:] < 0)
    roots = x[crossing] - y[crossing] * np.diff(x)[crossing] / np.diff(y)[crossing]
    knots = np.sort(np.r_[x, roots])
    return knots, np.maximum(0, np.interp(knots, x, y))


def profiled(traces, first, second, origin, n, span=1.0, read=0.005):
    pos = np.linspace(-span, span, n + 1)
    center = (pos[:-1] + pos[1:]) / 2

    def boxes(name, half):
        x, y = traces[name]
        peak = x[y.argmax()] if origin is None else origin
        lower_trace = nonnegative_envelope((x, y), -read)
        upper_trace = nonnegative_envelope((x, y), read)
        boxes = []
        for d in center:
            edges = peak + BINS + d
            boxes.append(
                (
                    raw_bands(lower_trace, edges, half, 0.0)[1],
                    raw_bands(upper_trace, edges, half, 0.0)[2],
                )
            )
        return np.array(boxes)

    p, q = boxes(first, span / n), boxes(second, span / n)
    pm, qm = boxes(first, 0.0), boxes(second, 0.0)
    output = {}
    for k in (1.0, 1.1, 1.25, 1.5, 2.0):

        def minimum(x, y):
            return float(
                np.min(
                    box_envelope(
                        x[:, None, 0], x[:, None, 1], y[None, :, 0], y[None, :, 1], k
                    )
                )
            )

        lower, upper = minimum(p, q), minimum(pm, qm)
        assert lower <= upper + 1e-12
        output[str(k)] = [lower, upper]

    def critical(x, y):
        lo_ratio = y[None, :, 0] / x[:, None, 1]
        hi_ratio = np.divide(
            y[None, :, 1],
            x[:, None, 0],
            where=x[:, None, 0] > 0,
            out=np.full(lo_ratio.shape, np.inf),
        )
        return float(max(1, np.min(lo_ratio.max(axis=-1) / hi_ratio.min(axis=-1))))

    output["critical_K"] = [critical(p, q), critical(pm, qm)]
    return output


def count_bound_batch(pc, qc, k):
    def intervals(c):
        n = c.sum(axis=1)[:, None]
        tail = 0.05 / (4 * c.shape[1])
        lower = beta.ppf(tail, np.maximum(c, 1), n - c + 1)
        upper = beta.ppf(1 - tail, c + 1, np.maximum(n - c, 1))
        return np.where(c == 0, 0, lower), np.where(c == n, 1, upper)

    pl, ph = intervals(pc)
    ql, qh = intervals(qc)
    return box_envelope(pl, ph, ql, qh, k)


def masks_experiment(p):
    # Designed with separate specified pilot distributions. The test counts are newly drawn.
    k = 1.10
    transfer = np.linspace(1, k, len(p))
    s = p * transfer
    s /= s.sum()
    extra = np.array([0.0, 0.0, 0.0, 0.0, 0.3, 0.7])
    pilot = 0.90 * s + 0.10 * extra
    optimal = grouping(p, pilot, k)
    all_bins = [[i] for i in range(len(p))]
    contiguous = [
        [list(range(i)), list(range(i, j)), list(range(j, len(p)))]
        for i, j in itertools.combinations(range(1, len(p)), 2)
    ]

    def combine(a, g):
        return np.stack([a[..., indices].sum(axis=-1) for indices in g], axis=-1)

    value = lambda g: fractions(combine(p, g), combine(pilot, g), k)[0]
    best = max(contiguous, key=value)
    designs = {"six": all_bins, "certificate": optimal, "contiguous": best}
    rng = np.random.default_rng(216086)
    results = []
    for f in (0.0, 0.05, 0.10):
        q = (1 - f) * s + f * extra
        for n in (1000, 10000, 100000):
            pc = rng.multinomial(n, p, size=500)
            qc = rng.multinomial(n, q, size=500)
            for name, g in designs.items():
                lower = count_bound_batch(combine(pc, g), combine(qc, g), k)
                results.append(
                    dict(
                        f=f,
                        n=n,
                        design=name,
                        positive=int(sum(lower > 1e-10)),
                        miss_coverage=int(sum(lower > f + 1e-10)),
                        repeats=len(lower),
                    )
                )
    return dict(
        masks=designs,
        pilot_lower={name: value(g) for name, g in designs.items()},
        trials=results,
    )


if __name__ == "__main__":
    rng = np.random.default_rng(11601)
    differences = []
    for _ in range(100):
        pl, ql = rng.uniform(0.001, 0.7, size=(2, 6))
        ph = pl + rng.uniform(0, 0.3, size=6)
        qh = ql + rng.uniform(0, 0.3, size=6)
        k = rng.uniform(1, 2)
        differences.append(
            abs(box_envelope(pl, ph, ql, qh, k) - fractional_lp(pl, ph, ql, qh, k))
        )
    assert max(differences) < 1e-8
    traces = read_traces()
    comparisons = [
        ("Mes_P", "Mes_D3", None),
        ("Mes_D2", "Mes_D3", None),
        ("M_P", "M_D1", None),
        ("Mes_77", "Mes_late", 464.0),
        ("M_77", "M_late", 475.0),
    ]
    profile = {
        a + "/" + b: {n: profiled(traces, a, b, o, n) for n in (1, 8, 32, 64)}
        for a, b, o in comparisons
    }
    device = json.loads((OUT / "device-results.json").read_text())
    result = dict(
        max_lp_error=max(differences),
        profile=profile,
        design=masks_experiment(np.array(device["Mes_P/Mes_D3"]["p"])),
    )
    (OUT / "design-results.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n"
    )
