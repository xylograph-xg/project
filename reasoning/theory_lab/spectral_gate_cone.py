"""Test three gated band spectra against two fixed nonnegative source spectra."""

from itertools import combinations
from research_paths import RESEARCH
import json

import numpy as np
from scipy.optimize import linprog

RUN = RESEARCH / "time-gate-spectral-cone"
GATES = ("1.6 ns", "30.5 ns", "1–10 µs", "steady")


def directional(p,q,s):
    p,q,s=(x/x.sum() for x in (p,q,s))
    u=p-s
    ts=[0.,1.]
    for i,j in combinations(range(q.size),2):
        den=q[j]*u[i]-q[i]*u[j]
        if abs(den)>1e-18:
            x=(q[i]*s[j]-q[j]*s[i])/den
            if 0<x<1: ts.append(x)
    grid=np.asarray(ts)
    ratios=q/(s+grid[:,None]*u)
    spread=ratios.max(1)/ratios.min(1)
    j=int(np.argmin(spread))
    return float(np.sqrt(spread[j])),float(grid[j])


def fit_middle(lower, upper, index):
    """Find a feasible nonnegative scale pair for raw mass boxes (positive totals)."""
    ends = [i for i in range(3) if i != index]
    inequalities = np.vstack((lower[ends].T, -upper[ends].T))
    rhs = np.r_[upper[index], -lower[index]]
    fit = linprog(
        [0.0, 0.0], A_ub=inequalities, b_ub=rhs, bounds=(0, None), method="highs"
    )
    if fit.status == 2:
        return None
    if not fit.success:
        raise ValueError(fit.message)
    return fit.x.tolist()


def compatible(lower, upper):
    if np.any(lower < 0) or np.any(upper < lower) or not np.all(lower.sum(axis=1) > 0):
        raise ValueError(
            "Nonnegative ordered boxes with guaranteed positive gate totals required"
        )
    return {i: w for i in range(3) if (w := fit_middle(lower, upper, i)) is not None}


def limit(feasible, start, stop):
    if feasible(start):
        return start
    if not feasible(stop):
        raise ValueError("Upper end fails to bracket a feasible model")
    for _ in range(40):
        mid = (start + stop) / 2
        if feasible(mid):
            stop = mid
        else:
            start = mid
    return stop


def thresholds(values, widths):
    # All spectra have unit reported peak. The additive radius is in peak-height units.
    def can_read(radius):
        lo = np.maximum(0, values - widths * radius)
        if not np.all(lo.sum(axis=1) > 0):
            # All cells have strictly positive upper endpoints. A gate with zero lower
            # bounds can always realise a small positive copy of one of the others.
            return any(
                fit_middle(lo, values + widths * radius, i) is not None
                for i in range(3)
                if np.any(lo[i] > 0)
            ) or any(not np.any(l) for l in lo)
        return bool(compatible(lo, values + widths * radius))

    radius = limit(can_read, 0.0, 1.0)
    critical = limit(lambda k: bool(compatible(values / k, values)), 1.0, 1e4)
    return dict(
        peak_height_radius=radius,
        relative_response=critical,
        middles={
            GATES[i]: v
            for i, v in compatible(
                np.maximum(0, values - widths * (radius + 1e-7)),
                values + widths * (radius + 1e-7),
            ).items()
        },
    )


def run():
    read = json.loads((RUN / "bands.json").read_bytes())
    widths = np.diff(read["edges_nm"])
    result = {}
    for panel, levels in read["panels"].items():
        result[panel] = {}
        for threshold, bands in levels.items():
            values = np.array([bands[k]["central"] for k in GATES])
            lower = np.array([bands[k]["lower"] for k in GATES])
            upper = np.array([bands[k]["upper"] for k in GATES])
            gate_tests = {}
            for triple in combinations(range(4), 3):
                idx = list(triple)
                fit = thresholds(values[idx], widths)
                # Convert local positions back to the named gates for mixed triples.
                fit["middles"] = {
                    GATES[idx[GATES.index(k)]]: v for k, v in fit["middles"].items()
                }
                fit["unseen_free"] = {
                    GATES[idx[i]]: v
                    for i, v in compatible(lower[idx], upper[idx]).items()
                }
                gate_tests[" / ".join(GATES[i] for i in triple)] = fit
            result[panel][threshold] = gate_tests
    (RUN / "gate-results.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    run()
