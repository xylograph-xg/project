"""Finite-gate moments of a nonnegative decreasing encounter photon flux."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import argparse
import hashlib
from theory_lab.box_search import search_boxes
import json
import os
import tempfile
import time
from functools import lru_cache

import numpy as np
from scipy.optimize import linprog, minimize
from scipy.special import exprel

from theory_lab.npb_monotone_gates import monotone_problem, solve
from theory_lab.npb_photon_balance import OUT, load_series
from theory_lab.npb_raw_gates import Gates


def primitive(x, k):
    """Integral of (exp(k*s)-1)/k, with a stable k=0 limit."""
    z = k*x
    small = abs(z)<.005
    out = np.empty_like(x)
    u = z[small]
    out[small] = x[small]**2*(.5+u*(1/6+u*(1/24+u*(1/120+u*(1/720+u/5040)))))
    if np.any(~small):
        out[~small] = (np.expm1(z[~small])-z[~small])/k**2
    return out


class StepMoments:
    def __init__(self, gates, split):
        self.gates = gates
        edges = gates.edges()
        mesh = edges[:-1,None]+np.diff(edges)[:,None]*np.arange(split)/split
        self.s = np.r_[mesh.ravel(),edges[-1]]
        self.u = np.maximum(0., self.s-gates.start[:,None])
        self.v = np.maximum(0., self.s-gates.stop[:,None])
        self.width = (gates.stop-gates.start)[:,None]
        self.direct = (self.u-self.v)/self.width
        self.active = gates.membership(self.s)/self.width
        self.kernel = lru_cache(maxsize=12)(self._kernel)

    def _kernel(self, k):
        b = np.exp(k*(self.s[-1]-self.gates.stop))*exprel(k*self.width[:,0])
        area = (primitive(self.u,k)-primitive(self.v,k))/self.width
        slope = (self.u*exprel(k*self.u)-self.v*exprel(k*self.v))/self.width
        # Supremum of A'' on the open subcell, including its one-sided boundary values.
        curvature = k*slope[:,1:]+self.active
        return b,area,curvature

    def response(self, params):
        k,c,leak = params
        b,area,_ = self.kernel(k)
        matrix = np.where(self.gates.ph[:,None],c*area+leak*self.direct,self.direct)
        return np.column_stack([self.gates.ph*b,matrix])/self.gates.value[:,None]

    def envelope(self, low, high=None):
        lower = self.response(low)
        if high is None:
            upper = lower
        else:
            upper = self.response(high)
            # A convex C^2 component lies between its chord and the chord minus
            # (1/2)*sup(A'')*(s-left)*(right-s). Quadratic Bernstein weights
            # turn this enclosure into one extra pair of columns per subcell.
            _,_,curvature = self.kernel(low[0])
            correction = (low[1]*self.gates.ph/self.gates.value)[:,None]*curvature*np.diff(self.s)**2/4
            lower = np.c_[lower, .5*(lower[:,1:-1]+lower[:,2:])-correction]
            upper = np.c_[upper, .5*(upper[:,1:-1]+upper[:,2:])]
        return lower, upper

    def optimize(self, low, high=None, witness=False):
        lower, upper = self.envelope(low, high)
        col_scale = np.maximum(1.,np.max(abs(upper),axis=0))
        nobs = len(self.gates.start)
        mat = np.vstack([lower/col_scale,-upper/col_scale])
        sol = linprog(np.r_[np.zeros(len(col_scale)),1.],
                      A_ub=np.c_[mat,-np.ones(len(mat))], b_ub=np.r_[np.ones(nobs),-np.ones(nobs)],
                      method='highs',options={'primal_feasibility_tolerance':1e-9,
                                             'dual_feasibility_tolerance':1e-9})
        if not sol.success:
            raise RuntimeError(sol.message)
        if witness:
            if high is not None:
                raise ValueError("An outer relaxation cannot be used as a physical witness")
            coef = sol.x[:-1]/col_scale
            err = lower @ coef-1
            selected = np.flatnonzero(coef[1:]>0)
            return dict(parameters=list(low), terminal_ph=coef[0], upper=max(abs(err)),
                        steps_ms=self.s[selected].tolist(), step_heights=coef[1:][selected].tolist(),
                        relative_residual=err.tolist())
        return sol.fun


def initial_box(eps, gates):
    ph = np.c_[gates.start[gates.ph],gates.value[gates.ph]]
    df = np.c_[gates.start[~gates.ph],gates.value[~gates.ph]]
    ratio = gates.stop[0]/gates.start[0]-1
    data = monotone_problem(ph,df,eps,gate_ratio=ratio)
    bounds = []
    for idx in (0,1,2):
        objective=np.zeros(len(data[-1]))
        objective[idx]=1.
        bounds.append([max(0.,solve(data,objective).fun-1e-8),-solve(data,-objective).fun+1e-8])
    return np.array(bounds).T


def write_receipt(path, data):
    payload = json.dumps(data, indent=2, allow_nan=False) + "\n"
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as tmp:
        tmp.write(payload)
    os.replace(tmp.name, path)


def global_search(split, target_gap, max_boxes, tag, centered=False):
    start = time.monotonic()
    raw = Gates.from_curves(*load_series(85))
    if centered:
        raw.stop = raw.start*1.05
        raw.start = raw.start*.95
    moments = StepMoments(raw,split)
    root = initial_box(.20,raw)
    # Development fit finds only an upper bound. The complete box is retained below.
    start_at = np.array([.001,.011,.052])
    fixed = minimize(lambda p:moments.optimize(p), start_at, method='Nelder-Mead',
                     bounds=list(zip(*root)),options={'maxiter':250,'xatol':1e-7,'fatol':1e-7})
    best = moments.optimize(fixed.x,witness=True)
    if best['upper']>=.20:
        raise RuntimeError("Anchor used to restrict the global box failed")
    out = OUT/(tag+'.json')
    states = search_boxes(root, max_boxes, target_gap, moments.optimize,
                         best, lambda w: w["upper"],
                         lambda mid: moments.optimize(mid, witness=True), every=128, warmup=60)
    for examined, lower, active, best, status in states:
        write_receipt(out,dict(centered=centered,split=split,target_gap=target_gap,boxes_evaluated=examined,
                               active_boxes=active,lower=lower,upper=best['upper'],
                               root=root.tolist(),witness=best,elapsed_seconds=time.monotonic()-start,
                               **status, input_sha256={name:hashlib.sha256((OUT/name).read_bytes()).hexdigest()
                                                       for name in ('npb-ph-decays.json','npb-df-decays.json')}))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--split',type=int,default=1)
    parser.add_argument('--gap',type=float,default=.0015)
    parser.add_argument('--boxes',type=int,default=8000)
    parser.add_argument('--tag',default='step-flux')
    parser.add_argument('--centered',action='store_true')
    args=parser.parse_args()
    global_search(args.split,args.gap,args.boxes,args.tag,args.centered)
