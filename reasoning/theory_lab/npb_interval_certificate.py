"""Small contradictions in the 85 K PH/DF balance. Integrals use log-log interpolation."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np
from scipy.optimize import linprog

from theory_lab.npb_photon_balance import OUT, integral, load_series, power_interp


def tagged_rows(ph, df, gates, eps):
    low, high = 1 - eps, 1 + eps
    q, f = power_interp(gates, ph), power_interp(gates, df)
    count = len(gates)
    area = np.array([[integral(s, a, b) for s in (ph, df)]
                     for a, b in zip(gates, gates[1:])])
    prefix = np.vstack([np.zeros(2), np.cumsum(area, axis=0)])
    left, right = np.triu_indices(count, k=1)
    aq, af = (prefix[right] - prefix[left]).T
    # Variables k, c, leak coefficient ell, product v=k*ell. Both gate endpoints
    # have bounded true intensities. Positive conversion makes pure PH nonincreasing.
    lower = np.c_[low*aq, low*af, low*f[left]-high*f[right], -high*af]
    upper = np.c_[-1.1*high*aq, -1.1*high*af, low*f[right]-high*f[left], 1.1*low*af]
    conversion_only = lower.copy()
    conversion_only[:, 0] = conversion_only[:, 3] = 0
    delta = high*q[left]-low*q[right]
    matrix = np.vstack([lower, upper, conversion_only])
    limits = np.r_[delta, high*q[right]-low*q[left], delta]
    tags = [(family, float(gates[i]), float(gates[j])) for family in
            ('min_drop', 'max_drop', 'min_collision_drop') for i, j in zip(left, right)]
    # Geometry-only loose maxima using first and last gate of this very set.
    ell_max = high*q[0]/(low*f[0])
    tail = low*q[-1] - ell_max*high*f[-1]
    if tail <= 0:
        raise ValueError("No rate ceiling from the last gate")
    kmax = np.log(high*q[0]/tail)/(gates[-1]-gates[0])
    matrix = np.vstack([matrix, [1,0,0,0], [0,0,1,0], [0,0,-kmax,1],
                        [-ell_max,0,0,1], [ell_max,0,kmax,-1]])
    limits = np.r_[limits, kmax, ell_max, 0., 0., kmax*ell_max]
    tags.extend((label,) for label in ('k_max','ell_max','v_le_Kell','v_le_Ek','v_ge_Kell_plus_Ek_minus_KE'))
    return matrix, limits, tags


def certificate(ph, df, gates, eps):
    matrix, limits, tags = tagged_rows(ph, df, gates, eps)
    # Positive scalings condition the four columns and make distant gates comparable.
    scale = np.maximum(np.max(abs(matrix)*[.005,.01,.05,.0002], axis=1), abs(limits))
    scaled = matrix / scale[:, None]
    normalized_rhs = limits / scale
    weights = linprog(normalized_rhs, A_ub=-scaled.T, b_ub=np.zeros(4),
                      A_eq=np.ones((1,len(scale))), b_eq=[1.], bounds=(0,None),
                      method='highs')
    if not weights.success:
        raise RuntimeError(weights.message)
    if weights.fun >= -1e-9:
        return dict(excluded=False)
    use = weights.x > 1e-10
    multipliers = weights.x[use]/scale[use]
    combined = multipliers @ matrix[use]
    rhs = multipliers @ limits[use]
    assert min(combined) > -1e-8 and rhs < -1e-9
    reduced = linprog(np.zeros(4), A_ub=matrix[use], b_ub=limits[use], method='highs-ipm',
                      options={'presolve': False})
    assert reduced.status == 2
    return dict(excluded=True, covered_parameters=['k','c','ell','v=k*ell'],
                rows=[dict(label=tags[i], coefficients=matrix[i].tolist(), upper=limits[i], weight=w)
                      for i,w in zip(np.flatnonzero(use), multipliers)],
                combined_lhs=combined.tolist(), combined_rhs=rhs)


def run():
    ph, df = load_series(85)
    t = ph[:,0]
    t = t[(t>=1)&(t<=300)]
    profiles = []
    for name, gates in [('all_PH',t), ('early_PH_plus_9',np.unique(np.r_[t[t<=2],np.geomspace(1,300,10)])),
                        ('nine',np.geomspace(1,300,10))]:
        lo, hi = .01, .24
        for _ in range(19):
            mid = (lo+hi)/2
            mat, rhs, _ = tagged_rows(ph, df, gates, mid)
            status = linprog(np.zeros(4), A_ub=mat, b_ub=rhs, method='highs',
                             options={'primal_feasibility_tolerance':1e-9}).status
            if status not in (0,2):
                raise RuntimeError(f'Unexpected LP status {status}')
            if status == 2:
                lo = mid
            else:
                hi = mid
        profiles.append(dict(name=name, gates_ms=gates.tolist(), tolerance_bracket=[lo,hi],
                             at_ten_percent=certificate(ph,df,gates,.10)))
    return profiles


if __name__ == '__main__':
    (OUT/'interval-certificate.json').write_text(json.dumps(run(), indent=2, allow_nan=False)+'\n')
