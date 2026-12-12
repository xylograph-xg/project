"""Necessary conversion span with bounded DF contamination of a gated PH curve."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np
from scipy.optimize import linprog

from theory_lab.npb_photon_balance import OUT, integral, load_series, power_interp
from theory_lab.npb_subband import predictions, photon_plan


def feasible_span_test(ph, df, gates, eps, cap, kmax):
    q = power_interp(gates, ph)
    f = power_interp(gates, df)
    a = np.array([integral(ph, x, y) for x, y in zip(gates, gates[1:])])
    d = np.array([integral(df, x, y) for x, y in zip(gates, gates[1:])])
    lo, hi = 1-eps, 1+eps
    times = np.unique(np.r_[gates, ph[:, 0], df[:, 0]])
    times = times[(times >= gates[0]) & (times <= gates[-1])]
    alpha_max = min(cap * hi*q[0]/(lo*f[0]),
                    np.min(hi*power_interp(times, ph)/(lo*power_interp(times, df))))
    # Variables k, lower c, upper c, alpha, k*alpha (outer relaxation), pure PH endpoints.
    n = len(gates)
    identity = np.eye(n)
    drop = identity[:-1] - identity[1:]
    columns = 5+n
    mat, rhs = [], []

    def add(coefficients, limit=0.):
        mat.append(coefficients)
        rhs.append(limit)

    for i in range(n):
        add(np.r_[0., 0., 0., lo*f[i], 0., identity[i]], hi*q[i])
        add(np.r_[0., 0., 0., -hi*f[i], 0., -identity[i]], -lo*q[i])
    add(np.r_[0., 0., 0., (1-cap)*lo*f[0], 0., -cap*identity[0]])
    for ai, di, dz in zip(a, d, drop):
        add(np.r_[lo*ai, lo*di, 0., 0., -hi*di, -dz])
        add(np.r_[-1.1*hi*ai, 0., -1.1*hi*di, 0., 1.1*lo*di, dz])
        add(np.r_[0., lo*di, 0., 0., 0., -dz])
    # McCormick hull of product over [0,kmax] x [0,alpha_max].
    add(np.r_[-alpha_max, 0., 0., 0., 1., np.zeros(n)])
    add(np.r_[0., 0., 0., -kmax, 1., np.zeros(n)])
    add(np.r_[alpha_max, 0., 0., kmax, -1., np.zeros(n)], kmax*alpha_max)
    bounds = [(0,kmax), (0,None), (0,None), (0,alpha_max)] + [(0,None)]*(1+n)
    def feasible(r):
        span = np.zeros(columns)
        span[1:3] = [-r, 1.]
        result = linprog(np.zeros(columns), A_ub=np.vstack([mat, span]), b_ub=np.r_[rhs, 0.],
                         bounds=bounds, method='highs',
                         options={'primal_feasibility_tolerance': 1e-9})
        if result.status not in (0, 2):
            raise RuntimeError(result.message)
        return result.success

    return feasible


def span_bound(feasible):
    if feasible(1.):
        return 1.
    left, right = 1., 2.
    while not feasible(right):
        right *= 2
        if right > 1e6:
            raise ValueError("No finite test span found for these inputs")
    for _ in range(30):
        middle = (left+right)/2
        if feasible(middle):
            right = middle
        else:
            left = middle
    return left


def run():
    ph, df = load_series(85)
    prior = json.loads((OUT/'spectral-leak.json').read_text())['profile']
    old_span = json.loads((OUT/'yield-variation.json').read_text())['temperature_runs']
    results = []
    for start in (1., 2.):
        gates = np.geomspace(start, 300, 10)
        profile = next(r for r in prior if r['T']==85 and r['start_ms']==start
                       and r['relative_tolerance']==.10)
        rows = [dict(first_gate_leak_fraction_cap=u,
                     conversion_span_lower=span_bound(feasible_span_test(
                         ph, df, gates, .10, u, profile['k_upper'])))
                for u in (0., .05, .10, .20, .30, .36, .40, .50, 1.)]
        ref = next(r['ratio'] for r in old_span if r['T']==85 and r['start_ms']==start
                   and r['tolerance']==.10 and r['k_fixed'] is None)
        spans = np.array([r['conversion_span_lower'] for r in rows])
        assert abs(spans[0]-ref)<1e-4 and np.all(np.diff(spans)<=1e-7) and spans[-1]==1.
        left, right = 0., 1.
        for _ in range(28):
            mid = (left+right)/2
            if feasible_span_test(ph, df, gates, .10, mid, profile['k_upper'])(1.):
                right = mid
            else:
                left = mid
        # Round down on the excluded side before using a numeric LP threshold for design.
        w = np.floor(left*10000)/10000
        design = predictions(dict(profile, physical_fraction_lower=w))
        design['photon_plan'] = photon_plan(design['pure_leak_subband_max'],
                                           design['pure_yield_subband_min'])
        results.append(dict(constant_yield_cap_bracket=[left, right], subband_design=design,
                            start_ms=start, gates_ms=gates.tolist(), k_upper_per_ms=profile['k_upper'],
                            tolerance=.10, mixed=rows, pure_yield_reference=ref))
    return results


if __name__ == '__main__':
    (OUT/'mixed-yield.json').write_text(json.dumps(run(), indent=2)+'\n')
