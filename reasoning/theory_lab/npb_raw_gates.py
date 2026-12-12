"""NPB gate observations without interpolated flux. All times are in milliseconds."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
from dataclasses import dataclass

import numpy as np
from numpy.polynomial.legendre import leggauss
from scipy.optimize import linprog

from theory_lab.npb_photon_balance import OUT, load_series

GATE_RATIO = .10


@dataclass
class Gates:
    start: np.ndarray
    stop: np.ndarray
    ph: np.ndarray
    value: np.ndarray

    @classmethod
    def from_curves(cls, ph, df, width=GATE_RATIO):
        records = sorted((t, name, y) for name, series in [('PH',ph),('DF',df)]
                         for t,y in series if 1 <= t <= 300)
        start = np.array([row[0] for row in records])
        return cls(start, (1+width)*start,
                   np.array([row[1]=='PH' for row in records]), np.array([row[2] for row in records]))

    def edges(self):
        return np.unique(np.r_[self.start, self.stop])

    def membership(self, knots):
        return (self.start[:, None] <= knots[:-1]) & (self.stop[:, None] >= knots[1:])


def gate_basis(gates, knots, k):
    """Integrals of e^-kt times 1, F's linear hats, and their integrals from t to T."""
    if not np.all(np.isin(gates.edges(), knots)):
        raise ValueError("Each gate edge must occur in the knot grid")
    h = np.diff(knots)
    gx, gw = leggauss(8)
    u, weights = (1+gx)/2, gw/2
    t = knots[:-1,None] + h[:,None]*u
    moments = (h[:,None]*np.exp(-k*t)*weights) @ np.stack([u**0,u,u*u]).T
    e0,e1,e2 = moments.T
    n = len(knots)
    idx = np.arange(n-1)
    hats = np.zeros((n-1,n))
    hats[idx,idx], hats[idx,idx+1] = e0-e1, e1
    # Integral of a linear hat over the full cells strictly to the right.
    trapezoids = np.zeros_like(hats)
    trapezoids[idx,idx] = trapezoids[idx,idx+1] = h/2
    tails = np.vstack([np.cumsum(trapezoids[::-1],axis=0)[::-1][1:],np.zeros(n)])
    area = e0[:,None]*tails
    area[idx,idx] += h*(e0-2*e1+e2)/2
    area[idx,idx+1] += h*(e0-e2)/2
    weight = gates.membership(knots) / (gates.stop-gates.start)[:,None]
    return weight @ e0, weight @ area, weight @ hats


def matrix_at(gates, basis, c, leak):
    end, area, direct = basis
    columns = np.where(gates.ph[:, None], c*area+leak*direct, direct)
    return np.column_stack((gates.ph*end, columns))


def exclusive_witness(gates):
    edges = gates.edges()
    inside = gates.membership(edges)
    exclusive = inside & (inside.sum(axis=0) == 1)
    if not exclusive.any(axis=1).all():
        raise ValueError("At least one observation has no exclusive interval")
    idx = np.argmax(exclusive*np.diff(edges),axis=1)
    centers = (edges[idx]+edges[idx+1])/2
    knots = np.sort(np.r_[edges, centers])
    k, leak = .001, .06
    base, floor = .005, 1e-6
    basis = gate_basis(gates, knots, k)
    center_idx = knots.searchsorted(centers)
    for c in (1e-2,1e-3,1e-4,1e-5,1e-6):
        matrix = matrix_at(gates, basis, c, leak)
        coefficients = np.r_[base,np.full(len(knots),floor)]
        increments = np.linalg.solve(matrix[:,1+center_idx], gates.value-matrix@coefficients)
        if np.min(increments)>0:
            break
    else:
        raise ValueError("Failed to construct positive pulse heights")
    coefficients[1+center_idx] += increments
    errors = matrix @ coefficients/gates.value-1
    assert max(abs(errors))<1e-10
    shares = np.diff(edges)[idx]/(gates.stop-gates.start)
    nearby = np.interp(np.log(centers),np.log(gates.start[~gates.ph]),np.log(gates.value[~gates.ph]))
    return dict(kappa=k,c=c,leak=leak,B=base,knots_ms=knots.tolist(),
                shape=coefficients[1:].tolist(),minimum_exclusive_fraction=shares.min(),
                earliest_private_width_us=np.diff(edges)[idx[:2]].min()*1000,
                min_private_width_us=np.diff(edges)[idx].min()*1000,
                peak_vs_nearby_df_max=max((increments+floor)*np.exp(-k*centers-nearby)),
                max_marker_residual=max(abs(errors)))


def smooth_minimax(gates, knots, k, c, leak, monotone=False):
    matrix = matrix_at(gates, gate_basis(gates, knots, k), c, leak)/gates.value[:,None]
    size = matrix.shape[1]
    mat = np.vstack([np.c_[matrix,-np.ones(len(matrix))], np.c_[-matrix,-np.ones(len(matrix))]])
    rhs = np.r_[np.ones(len(matrix)),-np.ones(len(matrix))]
    if monotone:
        diff = np.diff(np.eye(len(knots)),axis=0)
        mat = np.vstack([mat, np.c_[np.zeros(len(diff)),diff,np.zeros(len(diff))]])
        rhs = np.r_[rhs,np.zeros(len(diff))]
    result = linprog(np.r_[np.zeros(size),1.], A_ub=mat, b_ub=rhs,
                     bounds=[(1e-8,None)]*size+[(0,None)],method='highs')
    if not result.success:
        raise RuntimeError(result.message)
    return result.fun, result.x[:-1]


def run():
    gates = Gates.from_curves(*load_series(85))
    witness = exclusive_witness(gates)
    knots = gates.edges()
    knots = np.sort(np.r_[knots, (knots[1:]+knots[:-1])/2])
    trials = []
    for k in (.0001,.001,.003):
        for c in (.0001,.001,.005,.01,.02):
            eps,p = smooth_minimax(gates,knots,k,c,0.)
            trials.append((eps,k,c,p))
    eps,k,c,p = min(trials,key=lambda trial:trial[0])
    q = gates.value[gates.ph]
    rise = (q[None,:]-q[:,None])/(q[None,:]+q[:,None])
    i,j = np.unravel_index(np.argmax(np.triu(rise,1)),rise.shape)
    return dict(gate_ratio=GATE_RATIO,starts_ms=gates.start.tolist(),stops_ms=gates.stop.tolist(),
                channels=np.where(gates.ph,'PH','DF').tolist(),observations=gates.value.tolist(),
                exact_constant_yield=witness,
                constant_yield_without_leak=dict(kappa=k,c=c,leak=0.,tolerance=eps,
                                                  knots_ms=knots.tolist(),B=p[0],shape=p[1:].tolist()),
                monotone_PH_necessary=dict(min_tolerance=rise[i,j], times=gates.start[gates.ph][[i,j]].tolist()))


if __name__ == '__main__':
    (OUT/'raw-gate-witness.json').write_text(json.dumps(run(),indent=2,allow_nan=False)+'\n')
