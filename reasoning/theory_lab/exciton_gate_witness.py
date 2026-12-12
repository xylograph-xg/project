"""Construct a shared two-mode trajectory and compare it to off-pulse TA scatter."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

from itertools import product
import json

import numpy as np
from scipy.optimize import linprog, minimize

from theory_lab.exciton_basin_network import OUT


def necessary(y, noise, multiplier, curvature_error=0.):
    inputs = np.concatenate(y[:-1], axis=1).T
    outputs = np.concatenate(y[1:], axis=1)
    errors = multiplier * np.tile(noise, (1, 2))
    out_errors = errors.copy()
    if curvature_error:
        # Divide the final optical matrix by any allowed positive curvature.
        # Independent division per entry relaxes the common-scalar constraint.
        lo, hi = y[2]-multiplier*noise, y[2]+multiplier*noise
        corners = np.stack([v/c for v in (lo,hi) for c in (1-curvature_error,1+curvature_error)])
        low, high = corners.min(axis=0), corners.max(axis=0)
        outputs[:, y.shape[2]:] = (low+high)/2
        out_errors[:, y.shape[2]:] = (high-low)/2
    for target in range(2):
        feasible = False
        for sign in product((-1, 1), repeat=2):
            # Unknowns are absolute values of the two coefficients of this row.
            lhs = np.vstack((inputs*sign-errors.T, -inputs*sign-errors.T))
            rhs = np.r_[outputs[target]+out_errors[target], -outputs[target]+out_errors[target]]
            lp = linprog([0., 0.], A_ub=lhs, b_ub=rhs, bounds=(0, None))
            if lp.success:
                feasible = True
                break
            if lp.status != 2:
                raise RuntimeError(lp.message)
        if not feasible:
            return False
    return True


def gain_fit(y, noise, base, separate):
    """Positive common gain at each delay, shared or allowed to vary with acquisition."""
    count = 4 if separate else 2
    def unpack(x):
        step = x[:4].reshape(2,2)
        first = x[4:12].reshape(2,4)
        gains = np.exp(x[12:-1]).reshape(2,-1)
        gains = np.repeat(gains, 2, axis=1) if separate else gains
        return step, np.stack([first, gains[0]*(step@first), gains[1]*(step@step@first)])

    def constraints(x):
        step, trial = unpack(x)
        residual = ((trial-y)/noise).ravel()
        tr, d = np.trace(step), np.linalg.det(step)
        return np.r_[x[-1]-residual, x[-1]+residual, tr, d-1e-7, 2-tr,
                     1-tr+d, tr**2-4*d-1e-8]

    initial = np.r_[base[:12], np.zeros(count), base[-1]+1e-5]
    sol = minimize(lambda x:x[-1], initial, method='SLSQP', constraints=[
        dict(type='ineq',fun=constraints)], bounds=[(None,None)]*12+[(-3.,3.)]*count+[(0,None)],
        options=dict(maxiter=1000,ftol=1e-10))
    x = sol.x if constraints(sol.x).min() >= -1e-7 and sol.x[-1]<initial[-1] else initial
    step, values = unpack(x)
    return dict(feasible_multiplier=float(np.max(abs(values-y)/noise)),
                step=step.tolist(), gains=np.exp(x[12:-1]).reshape(2,-1).tolist(),
                first=values[0].tolist(), normalized_by_observed_peak=True)


def fit(cases):
    y = np.concatenate([c['subtracted']['matrices'] for c in cases], axis=2)
    noise = np.concatenate([np.array([col['background_max_deviation'] for col in c['columns']]).T
                            for c in cases], axis=1)
    scale = np.max(abs(y))
    y, noise = y/scale, noise/scale

    def unpack(x):
        step = x[:4].reshape(2, 2)
        first = x[4:-1].reshape(2, 4)
        fit_y = np.stack([first, step @ first, step @ step @ first])
        return step, fit_y

    def constraints(x):
        step, fitted = unpack(x)
        error = ((fitted-y)/noise).ravel()
        trace, det = np.trace(step), np.linalg.det(step)
        # Two distinct positive real eigenvalues, both <= 1, in TA coordinates.
        return np.r_[x[-1]-error, x[-1]+error, det-1e-7, trace, 2-trace,
                     1-trace+det, trace**2-4*det-1e-8]

    best = None
    for decays in ((.83, .98), (.98, .83), (.6, .99)):
        start = np.r_[np.diag(decays).ravel(), y[0].ravel(), 50.]
        result = minimize(lambda x: x[-1], start, method='SLSQP',
                          constraints=[dict(type='ineq', fun=constraints)],
                          options=dict(ftol=1e-10, maxiter=600))
        if constraints(result.x).min() >= -1e-7 and (best is None or result.x[-1] < best[-1]):
            best = result.x
    if best is None:
        raise ValueError('no feasible fit')
    step, predicted = unpack(best)
    ratios = np.max(abs(predicted-y)/noise, axis=0)
    eigenvalues = np.linalg.eigvals(step)
    assert np.all(np.isreal(eigenvalues))
    assert eigenvalues.real.min() > 0 and eigenvalues.real.max() <= 1+1e-7
    low, high = 0., float(ratios.max()) + 1e-5
    assert necessary(y, noise, high)
    for _ in range(32):
        middle = (low+high)/2
        if necessary(y, noise, middle):
            high = middle
        else:
            low = middle
    gain_solution = gain_fit(y,noise,best,False)
    g1, g2 = np.ravel(gain_solution['gains'])
    attainable = abs(g2/g1**2-1.)
    left, right = 0., attainable + 1e-6
    assert gain_solution['feasible_multiplier'] < 1 and necessary(y,noise,1.,right)
    for _ in range(32):
        mid = (left+right)/2
        if necessary(y,noise,1.,mid):
            right = mid
        else:
            left = mid
    # Fix the unidentifiable geometric trend by making the first transition gain one.
    # The initial feasible gain has slack under one scatter, so optimize its curvature.
    def curvature_trial(x):
        matrix = x[:4].reshape(2,2)
        first = x[4:12].reshape(2,4)
        return np.stack([first, matrix@first, x[-1]*matrix@matrix@first])

    def curvature_constraints(x):
        delta = ((curvature_trial(x)-y)/noise).ravel()
        matrix = x[:4].reshape(2,2)
        tr, det = np.trace(matrix), np.linalg.det(matrix)
        return np.r_[1-delta, 1+delta, tr, det-1e-7, tr**2-4*det-1e-8]

    initial = np.r_[g1*np.ravel(gain_solution['step']), np.ravel(gain_solution['first']), g2/g1**2]
    trial = minimize(lambda x: (1-x[-1])**2, initial, method='SLSQP',
                     bounds=[(None,None)]*12+[(0.5,1.5)],
                     constraints=[dict(type='ineq',fun=curvature_constraints)],
                     options=dict(ftol=1e-12,maxiter=800))
    # Retain a few ppm of tolerance inside the empirical box.
    for fraction in (0.0001, 0.001, 0.01, 1.):
        candidate = (1-fraction)*trial.x+fraction*initial
        if curvature_constraints(candidate).min() >= 0.:
            break
    else:
        raise ValueError('no constructive curvature witness')
    curvature_witness = dict(curvature=float(candidate[-1]),
                             observed_step=candidate[:4].reshape(2,2).tolist(),
                             first_normalized=candidate[4:12].reshape(2,4).tolist(),
                             noise_multiplier=float(np.max(abs(curvature_trial(candidate)-y)/noise)))
    attainable = abs(candidate[-1]-1)
    assert attainable >= left
    return dict(curvature_witness_at_one=curvature_witness,curvature_error_necessary_at_one=left,
                curvature_error_sufficient_at_one=attainable,
                shared_gate_gains=gain_solution,
                dose_specific_gate_gains=gain_fit(y,noise,best,True),
                normalization_peak=float(scale), necessary_multiplier_floor=low, necessary_at_one=necessary(y, noise, 1.),
                column_order=['400 low', '800 low', '400 next', '800 next'],
                feasible_noise_multiplier=float(ratios.max()), entry_ratios=ratios.tolist(),
                step=step.tolist(), eigenvalues=eigenvalues.real.tolist(),
                predicted=(scale*predicted).tolist(), observed=(scale*y).tolist(),
                negative_delay_max_per_channel=(scale*noise).tolist())


if __name__ == '__main__':
    cases = json.loads((OUT/'material-gates.json').read_text())['cases']
    result = fit(cases)
    (OUT/'material-gate-witness.json').write_text(json.dumps(result, indent=2)+'\n')
    print(result['feasible_noise_multiplier'], result['eigenvalues'])
