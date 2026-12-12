"""Three-gate closure under independent, positive band gains at every delay."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import mpmath as mp
import numpy as np
from scipy.optimize import minimize

from theory_lab.exciton_basin_network import OUT


def transfer_numerator(later, earlier):
    # Entries of later @ adj(earlier), valid also for interval operands.
    (a, b), (c, d) = earlier
    return [[x*d-y*c, y*a-x*b] for x, y in later]


def det(m):
    (a,b),(c,d) = m
    return a*d-b*c


def incompatible(y, errors, multiplier, scalar):
    matrices = [[[mp.iv.mpf([float(v-multiplier*err), float(v+multiplier*err)])
                  for v, err in zip(values, error_row)] for values,error_row in zip(gate, errors)]
                for gate in y]
    first, middle, last = matrices
    da, dc = det(first), det(middle)
    if 0 in da or 0 in dc:
        return False
    a = [v/da for row in transfer_numerator(middle, first) for v in row]
    c = [v/dc for row in transfer_numerator(last, middle) for v in row]
    if any(float((x*z).b) < 0 for x,z in zip(a,c)):
        return True
    if scalar:
        return any(0 not in (a[i]*c[j]-a[j]*c[i]) for i in range(4) for j in range(i))
    return 0 not in (a[0]*a[3]*c[1]*c[2] - c[0]*c[3]*a[1]*a[2])


def certificate(y, errors, scalar):
    low, high = 0., 1.
    while incompatible(y, errors, high, scalar):
        high *= 2
    if not incompatible(y, errors, 0, scalar):
        return 0.
    for _ in range(35):
        mid = (low+high)/2
        if incompatible(y, errors, mid, scalar):
            low = mid
        else:
            high = mid
    return float(low)


def drift_witness(y, errors, scalar):
    # The first two optical matrices may move within the same error boxes as the last.
    scale = abs(y).max()
    y, errors = y/scale, errors/scale

    def predicted(x):
        first, middle = x[:8].reshape(2,2,2)
        left = np.exp(x[8]) if scalar else np.exp(x[8:10])[:, None]
        right = np.ones(2) if scalar else np.array([np.exp(x[10]),1.])
        last = left*((middle@np.linalg.inv(first))*right)@middle
        return np.stack([first, middle, last])

    def constraints(x):
        residual = ((predicted(x)-y)/errors).ravel()
        first, middle = x[:8].reshape(2,2,2)
        step = middle@np.linalg.inv(first)
        if not scalar:
            step = np.diag([np.exp(x[10]),1.])@step
        trace, product = np.trace(step), np.linalg.det(step)
        return np.r_[x[-1]-residual, x[-1]+residual, trace, product-1e-8,
                     trace**2-4*product-1e-7]

    count = 1 if scalar else 3
    start = np.r_[y[:2].ravel(), np.zeros(count), 10.]
    sol = minimize(lambda x:x[-1], start, method='SLSQP',
                   bounds=[(None,None)]*8+[(-4.,4.)]*count+[(0.,None)],
                   constraints=[dict(type='ineq',fun=constraints)],
                   options=dict(ftol=1e-10,maxiter=500))
    fit = predicted(sol.x)
    mult = float(np.max(abs(fit-y)/errors))
    step = fit[1]@np.linalg.inv(fit[0])
    if not scalar:
        step = np.diag([np.exp(sol.x[10]),1.])@step
    eigen = np.linalg.eigvals(step)
    if not np.isreal(eigen).all() or min(eigen.real) <= 0:
        raise ValueError('two positive observed-coordinate modes required')
    # A free common linear trend in the three gains can rescale all latent factors.
    return dict(feasible_multiplier=mult, unscaled_eigenvalues=eigen.real.tolist(), positive_factors=np.exp(sol.x[8:-1]).tolist(),
                fitted=(fit*scale).tolist())


def evaluate(case):
    y = np.array(case['subtracted']['matrices'])
    errors = np.array([c['background_max_deviation'] for c in case['columns']]).T
    transfers = [np.linalg.solve(early.T, late.T).T for early, late in zip(y, y[1:])]
    return dict(transfers=[m.tolist() for m in transfers],
                cross_ratios=[m[0,0]*m[1,1]/(m[0,1]*m[1,0]) for m in transfers],
                scalar_witness=drift_witness(y,errors,True),
                diagonal_witness=drift_witness(y,errors,False),
                same_signs=bool(np.array_equal(np.sign(transfers[0]), np.sign(transfers[1]))),
                scalar_rejection_below_scatter=certificate(y,errors,True),
                diagonal_rejection_below_scatter=certificate(y,errors,False))


if __name__ == '__main__':
    cases = json.loads((OUT/'material-gates.json').read_text())['cases']
    # Positive gate-specific diagonal gains applied to a truly closed trajectory.
    f = np.array([[.78,.06],[.11,.84]])
    initial = np.array([[.8,.2],[.1,.7]])
    y = np.stack([initial,np.diag([.8,1.2])@f@initial,np.diag([1.3,.7])@f@f@initial])
    zeros = np.zeros((2,2))
    assert not incompatible(y, np.ones((2,2)), 1e-12, False)
    assert incompatible(y, zeros, 0, True)
    results = [evaluate(case) for case in cases]
    (OUT/'material-gate-drift.json').write_text(json.dumps(results, indent=2)+'\n')
    print(results)
