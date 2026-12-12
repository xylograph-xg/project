"""Check the coarse-window design against intermediate markers and a full forward history."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np
from scipy.optimize import linprog

from theory_lab.npb_gated_witness import History, Observation, fit, independent_gate_check, observations
from theory_lab.npb_mixed_yield import feasible_span_test
from theory_lab.npb_photon_balance import OUT, load_series, power_interp
from theory_lab.npb_subband import photon_plan, predictions


def k_upper(ph, df, eps):
    # Positive pure PH cannot fall more slowly than exp(-k*(300-1)) for a proportional gate.
    q1, q2 = power_interp([1, 300], ph)
    f1, f2 = power_interp([1, 300], df)
    alpha_max = (1+eps)*q1/((1-eps)*f1)
    terminal_min = (1-eps)*q2-alpha_max*(1+eps)*f2
    if terminal_min <= 0:
        raise ValueError("Terminal gate supplies no finite lifetime bound")
    return np.log((1+eps)*q1/terminal_min)/299


def bracket(test, left, right, steps=22):
    if test(left) or not test(right):
        raise ValueError("Expected excluded and relaxed-feasible endpoints")
    for _ in range(steps):
        middle = (left+right)/2
        if test(middle):
            right = middle
        else:
            left = middle
    return [left, right]


def refined_profile(ph, df):
    marker_times = np.r_[ph[:, 0], df[:, 0]]
    coarse = np.geomspace(1, 300, 10)
    result = []
    for stop in (2., 300.):
        grid = np.unique(np.r_[coarse, marker_times[(marker_times>=1) & (marker_times<=stop)]])
        def passes(eps, cap):
            return feasible_span_test(ph, df, grid, eps, cap, k_upper(ph, df, eps))(1.)
        lower = bracket(lambda e: passes(e, 1.), .015, .24)
        cases = []
        for eps in (.10, .15, .20):
            if not passes(eps, 1.):
                cases.append(dict(tolerance=eps, relaxed_constant_feasible=False))
                continue
            fraction = ([0., 0.] if passes(eps, 0.) else
                        bracket(lambda u: passes(eps, u), 0., 1.))
            design = predictions(dict(physical_fraction_lower=np.floor(fraction[0]*10000)/10000,
                                      start_ms=1., relative_tolerance=eps))
            design['photon_plan'] = photon_plan(design['pure_leak_subband_max'],
                                               design['pure_yield_subband_min'])
            cases.append(dict(tolerance=eps, relaxed_constant_feasible=True,
                              minimum_cap_bracket=fraction, subband_design=design))
        result.append(dict(add_markers_through_ms=stop, start_ms=grid.tolist(),
                           tolerance_bracket=lower, cases=cases))
    return result


def full_witness(ph, df):
    prev = json.loads((OUT/'gated-witness.json').read_text())['parameters']
    k, c, leak = prev['kappa_per_ms'], prev['c'], prev['leak']
    history = History(np.array(prev['knots_ms']), k)
    series = {'PH': ph, 'DF': df}
    rows = observations(history, series)
    for t in np.geomspace(1, 300, 401):
        basis = history.gate(t)
        for channel, curve in series.items():
            rows.append(Observation(channel, 'interp', t, t, power_interp(t, curve), basis))
    caps = np.array([.095 if r.start<=2 and r.kind!='area' else
                     .13 if r.kind in ('area', 'endpoint') else .19 for r in rows])
    _, params, _ = fit(rows, c, leak, caps)
    def curves(grid):
        basis = history.gates(grid)
        b, area, shape = np.hsplit(basis, [1, 1+len(history.knots)])
        fbar = shape @ params[1:]
        return b[:, 0]*params[0] + c*(area @ params[1:]) + leak*fbar, fbar
    assert min(params)>0 and max(np.diff(params[1:]))<1e-9
    bounds = continuous_bounds(ph, df, curves)
    for ranges in bounds.values():
        for stop, eps in [(2, .10), (300, .20)]:
            low, high = ranges[stop]
            assert 1-eps < low <= high < 1+eps
    original = [r for r in rows if r.kind=='marker']
    return dict(parameters=dict(prev, B=params[0], shape_values=params[1:].tolist()),
                continuous_ratio_bounds=bounds,
                independent_check=independent_gate_check(history, params, c, leak, original))


def continuous_bounds(ph, df, curves):
    # Gated signals and each segment of the target power law are monotone.
    # Cross-endpoint ratios enclose the ratio everywhere inside each subinterval.
    markers = np.r_[ph[:, 0], df[:, 0]]
    grid = np.unique(np.r_[np.geomspace(1, 300, 6000), 2., markers[(markers>=1) & (markers<=300)]])
    qbar, fbar = curves(grid)
    bounds = {}
    for name, values, curve in [('PH', qbar, ph), ('DF', fbar, df)]:
        assert max(np.diff(values)) < 0
        target = power_interp(grid, curve)
        lower = values[1:] / np.maximum(target[:-1], target[1:])
        upper = values[:-1] / np.minimum(target[:-1], target[1:])
        bounds[name] = {}
        for stop in (2, 300):
            use = grid[1:] <= stop
            bounds[name][stop] = [lower[use].min(), upper[use].max()]
    return bounds


def variable_only(ph, df):
    # Pure P=exp(-kt)*q(t), F=exp(-kt)*f(t); c=-q'/f.
    markers = np.r_[ph[:, 0], df[:, 0]]
    knots = np.unique(np.r_[np.geomspace(1, 330, 81), markers[(markers>1) & (markers<330)]])
    history = History(knots, .001)
    starts = np.unique(np.r_[np.geomspace(1, 300, 401), markers[(markers>1) & (markers<300)]])
    size = len(knots)
    def shape_response(grid):
        return history.gates(grid)[:, -size:]
    basis = shape_response(starts)
    coeff = {}
    drop = np.zeros(size-1)
    c_floor = .001
    for name, curve in [('DF', df), ('PH', ph)]:
        ratios = basis / power_interp(starts, curve)[:, None]
        matrix = np.vstack([np.c_[ratios, -np.ones(len(starts))],
                            np.c_[-ratios, -np.ones(len(starts))],
                            np.c_[np.diff(np.eye(size), axis=0), np.zeros(size-1)]])
        rhs = np.r_[np.ones(len(starts)), -np.ones(len(starts)), -drop]
        sol = linprog(np.r_[np.zeros(size), 1.], A_ub=matrix, b_ub=rhs,
                      bounds=[(1e-7, None)]*size+[(0,None)], method='highs')
        if not sol.success:
            raise RuntimeError(sol.message)
        coeff[name] = sol.x[:-1]
        if name == 'DF':
            drop = c_floor*np.diff(knots)*np.maximum(coeff[name][:-1], coeff[name][1:])
    c_min = np.min(-np.diff(coeff['PH']) /
                   (np.diff(knots)*np.maximum(coeff['DF'][:-1], coeff['DF'][1:])))
    assert c_min >= c_floor-1e-9
    def curves(grid):
        response = shape_response(grid)
        return response @ coeff['PH'], response @ coeff['DF']
    bounds = continuous_bounds(ph, df, curves)
    for ranges in bounds.values():
        low, high = ranges[300]
        assert .9 < low <= high < 1.1
    return dict(kappa_per_ms=history.kappa, knots_ms=knots.tolist(), c_lower=c_min,
                coefficients={key: val.tolist() for key, val in coeff.items()},
                continuous_ratio_bounds=bounds)


if __name__ == '__main__':
    ph, df = load_series(85)
    result = dict(forward=full_witness(ph, df), pure_variable_yield=variable_only(ph, df),
                  profiles=refined_profile(ph, df))
    (OUT/'marker-balance.json').write_text(json.dumps(result, indent=2, allow_nan=False)+'\n')
