"""Forward histories for the 85 K NPB PH and DF gates. Time is in ms."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import hashlib
import json
from typing import NamedTuple

import numpy as np
from numpy.polynomial.legendre import leggauss
from scipy.integrate import solve_ivp
from scipy.interpolate import make_interp_spline
from scipy.optimize import linprog

from theory_lab.npb_photon_balance import OUT, integral, load_series, power_interp


GATE = 0.10
GAUSS_X, GAUSS_W = leggauss(8)


def quadrature(left, right, breaks):
    edges = np.unique(np.r_[left, breaks[(breaks > left) & (breaks < right)], right])
    half_width = np.diff(edges) / 2
    times = edges[:-1, None] + half_width[:, None] * (1 + GAUSS_X)
    weights = half_width[:, None] * GAUSS_W
    return times.ravel(), weights.ravel()


class Observation(NamedTuple):
    channel: str
    kind: str
    start: float
    stop: float
    value: float
    basis: np.ndarray


class History:
    """F = exp(-kt) f and P = exp(-kt) [B + c integral_t^T f]."""

    def __init__(self, knots, kappa):
        self.knots = knots
        self.kappa = kappa
        self.shape = make_interp_spline(knots, np.eye(len(knots)), k=1)
        self.area = self.shape.antiderivative()
        self.end = self.area(knots[-1])

    def basis(self, times):
        exp = np.exp(-self.kappa * times)
        return np.column_stack((exp, (self.end - self.area(times)) * exp[:, None],
                                self.shape(times) * exp[:, None]))

    def gate(self, start):
        times, weights = quadrature(start, start * (1 + GATE), self.knots)
        return (weights / (start * GATE)) @ self.basis(times)

    def gates(self, starts):
        """Integrate each gate in pieces at spline knots, batching basis evaluations."""
        starts = np.asarray(starts, dtype=float)
        if starts.ndim != 1 or np.any(starts <= 0):
            raise ValueError("expected positive gate starts")
        result = np.empty((len(starts), 1 + 2*len(self.knots)))
        for offset in range(0, len(starts), 256):
            left = starts[offset:offset+256]
            right = left * (1 + GATE)
            edges = np.clip(self.knots, left[:, None], right[:, None])
            edges = np.column_stack((left, edges, right))
            rows, cols = np.nonzero(np.diff(edges) > 0)
            half = (edges[rows, cols+1] - edges[rows, cols])/2
            t = edges[rows, cols, None] + half[:, None]*(1+GAUSS_X)
            basis = self.basis(t.ravel()).reshape(len(rows), len(GAUSS_X), -1)
            areas = np.einsum("ijk,j,i->ik", basis, GAUSS_W, half)
            values = np.add.reduceat(areas, np.flatnonzero(np.r_[True, np.diff(rows) != 0]), axis=0)
            result[offset:offset+len(left)] = values / (left[:, None]*GATE)
        return result

    def interval(self, left, right):
        breaks = np.r_[self.knots, self.knots / (1 + GATE)]
        times, weights = quadrature(left, right, breaks)
        return weights @ self.gates(times)


def observations(history, series):
    rows = []
    nine = np.geomspace(1, 300, 10)
    for channel, curve in series.items():
        for t, value in curve:
            if 1 <= t <= 300:
                rows.append(Observation(channel, 'marker', t, t, value, history.gate(t)))
        for t in np.unique(np.r_[nine, 2.]):
            rows.append(Observation(channel, 'endpoint', t, t, power_interp(t, curve), history.gate(t)))
        for a, b in zip(nine[:-1], nine[1:]):
            rows.append(Observation(channel, 'area', a, b, integral(curve, a, b), history.interval(a, b)))
    return rows


def response(rows, c, leak):
    channels, _, _, _, values, basis = zip(*rows)
    is_ph = np.array(channels) == 'PH'
    knot_count = (len(basis[0]) - 1) // 2
    b, area, shape = np.hsplit(np.array(basis), [1, 1 + knot_count])
    model = np.column_stack((b * is_ph[:, None], (c * area + leak * shape) * is_ph[:, None]
                             + shape * (~is_ph)[:, None]))
    return model / np.array(values)[:, None]


def fit(rows, c, leak, caps):
    """Minimax relative residual, with nonnegative decreasing f and positive terminal PH."""
    matrix = response(rows, c, leak)
    scaled = matrix / caps[:, None]
    data = scaled
    n = matrix.shape[1]
    monotone = np.diff(np.eye(n)[1:], axis=0)
    objective = np.r_[np.zeros(n), 1.]
    constraints = np.vstack([np.c_[data, -np.ones(len(data))],
                             np.c_[-data, -np.ones(len(data))],
                             np.c_[monotone, np.zeros(n - 2)]])
    rhs = np.r_[1 / caps, -1 / caps, np.zeros(n - 2)]
    fit_result = linprog(objective, A_ub=constraints, b_ub=rhs,
                         bounds=[(1e-8, None)] * n + [(0, None)], method='highs')
    if not fit_result.success:
        raise RuntimeError(fit_result.message)
    return fit_result.fun, fit_result.x[:-1], matrix @ fit_result.x[:-1] - 1


def independent_gate_check(history, params, c, leak, rows):
    """Propagate each kinetic law backwards and time-integrate its detector channels."""
    knots = history.knots
    k = history.kappa
    end_ph = np.exp(-k * knots[-1]) * params[0]
    f = params[1:]
    end_df = np.exp(-k * knots[-1]) * f[-1]
    # State: pure PH (model A), pure PH (model B), remaining integrated QA, QB, F.
    state = [end_ph, end_ph + leak * end_df, 0., 0., 0.]
    segments = []
    for j in reversed(range(len(knots) - 1)):
        slope = (f[j + 1] - f[j]) / (knots[j + 1] - knots[j])

        def rhs(t, y):
            exp = np.exp(-k * t)
            df = exp * (f[j] + slope * (t - knots[j]))
            return [-k * y[0] - c * df,
                    -k * y[1] - c * df + leak * exp * slope,
                    -(y[0] + leak * df), -y[1], -df]

        sol = solve_ivp(rhs, (knots[j + 1], knots[j]), state, dense_output=True,
                        method='DOP853', rtol=2e-11, atol=1e-13)
        if not sol.success:
            raise RuntimeError(sol.message)
        segments.append(sol.sol)
        state = sol.y[:, -1]
    segments.reverse()

    def remaining(t):
        i = np.clip(knots.searchsorted(t, side='right') - 1, 0, len(segments) - 1)
        return segments[i](t)[2:]

    model_error, gate_error = [], []
    for row in rows:
        if row.kind == 'area':
            continue
        t = row.start
        qa, qb, df = (remaining(t) - remaining(t * (1 + GATE))) / (t * GATE)
        model_error.append(abs(qb / qa - 1))
        expected = (response([row], c, leak) @ params).item() * row.value
        observed = qa if row.channel == 'PH' else df
        gate_error.append(abs(observed / expected - 1))
    assert max(model_error + gate_error) < 1e-7
    return dict(max_pair_relative_difference=max(model_error),
                max_ode_vs_quadrature_relative_difference=max(gate_error))


def run():
    ph, df = load_series(85)
    knots = np.r_[[1, 1.10, 1.20, 1.35, 1.47, 1.55, 1.62, 1.75, 1.9, 2.05, 2.2],
                  np.geomspace(2.3, 330., 50)]
    k, c, leak = .001, .010, .054
    history = History(knots, k)
    rows = observations(history, {'PH': ph, 'DF': df})
    early = np.array([row.kind != 'area' and row.start <= 2 for row in rows])
    wide = np.array([row.kind != 'marker' for row in rows])
    # Development weights prioritize the early gate and the previous nine-window test.
    caps = np.where(early, .09, np.where(wide, .12, .185))
    _, params, errors = fit(rows, c, leak, caps)
    assert np.all(np.diff(params[1:]) < 1e-8) and np.min(params) > 0
    records = []
    for row, error in zip(rows, errors):
        records.append(dict(channel=row.channel, kind=row.kind, start_ms=row.start,
                            interval_stop_ms=row.stop if row.kind == "area" else None,
                            gate_close_ms=None if row.kind == "area" else (1+GATE)*row.start,
                            observed=row.value, forward=row.value*(1+error),
                            relative_residual=error))
    summary = {}
    for label, use in [('early_markers', early & ~wide), ('early_with_endpoints', early),
                       ('endpoints_and_areas', wide), ('all_markers', ~wide)]:
        idx = np.flatnonzero(use)
        worst = idx[np.argmax(abs(errors[idx]))]
        summary[label] = dict(count=len(idx), max_abs_relative=abs(errors[worst]),
                              worst=records[worst])
    samples = []
    for t in (1., 1.25, 1.5, 1.7, 1.85, 2.):
        basis = history.gate(t)
        b, area, shape = np.split(basis, [1, len(knots) + 1])
        pbar = b.item() * params[0] + c * (area @ params[1:])
        fbar = shape @ params[1:]
        i = knots.searchsorted(t, side='right') - 1
        slope = (params[i+2] - params[i+1]) / (knots[i+1] - knots[i])
        c_var = c - leak * slope / np.interp(t, knots, params[1:])
        samples.append(dict(start_ms=t, stop_ms=t*(1+GATE), gate_df=fbar, gate_pure_ph_A=pbar,
                            gate_total_ph=pbar + leak*fbar, fraction_in_ph=leak*fbar/(pbar+leak*fbar),
                            instantaneous_c_B=c_var, eta_B_over_eta_A=c/c_var))
    assert summary['early_with_endpoints']['max_abs_relative'] < .10
    assert summary['endpoints_and_areas']['max_abs_relative'] < .13
    assert summary['all_markers']['max_abs_relative'] < .19
    assert min(v['eta_B_over_eta_A'] for v in samples) < .5
    return dict(inputs={s: hashlib.sha256((OUT/s).read_bytes()).hexdigest()
                        for s in ('npb-ph-decays.json', 'npb-df-decays.json')},
                temperature_K=85, gate_fraction=GATE, development_only=True,
                parameters=dict(kappa_per_ms=k, c=c, leak=leak, knots_ms=knots.tolist(),
                                shape_values=params[1:].tolist(), B=params[0]),
                summary=summary, examples=samples, observations=records,
                independent_check=independent_gate_check(history, params, c, leak, rows))


if __name__ == '__main__':
    (OUT/'gated-witness.json').write_text(json.dumps(run(), indent=2, allow_nan=False)+'\n')
