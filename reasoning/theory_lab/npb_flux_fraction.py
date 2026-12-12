"""Globally bound the DF fraction in one real PH gate for a monotone flux."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import argparse
import hashlib
from theory_lab.box_search import search_boxes
import json
import time

import numpy as np
from scipy.optimize import linprog, minimize

from theory_lab.npb_photon_balance import OUT, load_series
from theory_lab.npb_raw_gates import Gates
from theory_lab.npb_step_flux import StepMoments, initial_box, write_receipt


def fraction_lp(moments, target, eps, low, high=None, witness=False, coefficients=False):
    lower, upper = moments.envelope(low, high)
    # Charnes-Cooper normalization by Q_target / nominal_Q_target.
    scale = np.maximum(1.,np.max(abs(upper),axis=0))
    n = len(lower)
    mat = np.vstack([np.c_[lower/scale,-(1+eps)*np.ones(n)],
                     np.c_[-upper/scale,(1-eps)*np.ones(n)],
                     np.r_[lower[target]/scale,0.], np.r_[-upper[target]/scale,0.]])
    limits = np.r_[np.zeros(2*n),1.,-1.]
    direct = moments.direct[target]/moments.gates.value[target]
    numerator = np.r_[0.,low[2]*direct]
    if high is not None:
        numerator = np.r_[numerator,low[2]*(direct[:-1]+direct[1:])/2]
    sol = linprog(np.r_[numerator/scale,0.], A_ub=mat,b_ub=limits,
                  bounds=[(0,None)]*len(scale)+[(1/(1+eps),1/(1-eps))],
                  method='highs',options={'primal_feasibility_tolerance':1e-9,
                                         'dual_feasibility_tolerance':1e-9})
    if sol.status not in (0,2):
        sol = linprog(np.r_[numerator/scale,0.], A_ub=mat, b_ub=limits,
                      bounds=[(0,None)]*len(scale)+[(1/(1+eps),1/(1-eps))],
                      method='highs-ipm',options={'presolve':False})
    if sol.status==2:
        return None if witness or coefficients else np.inf
    if not sol.success:
        # A failed fixed-point solve is not an exhibited curve. A failed box solve
        # supplies only the trivial nonnegative lower bound, so it cannot prune.
        key = 'point' if high is None else 'box'
        moments.indeterminate[key] += 1
        if high is None:
            return None if witness or coefficients else np.inf
        return 0.
    if coefficients:
        if high is not None:
            raise ValueError("Coefficients require a fixed physical parameter point")
        return sol.x[:-1]/(scale*sol.x[-1])
    if not witness:
        return sol.fun
    if high is not None:
        raise ValueError("Relaxed solution is not a measurement history")
    coef = sol.x[:-1]/(scale*sol.x[-1])
    errors = lower@coef-1
    w = (numerator@coef)/(1+errors[target])
    assert abs(w-sol.fun)<1e-7 and max(abs(errors))<eps+1e-7
    selected=np.flatnonzero(coef[1:]>0)
    return dict(parameters=list(low),terminal_ph=coef[0],steps_ms=moments.s[selected].tolist(),
                step_heights=coef[1:][selected].tolist(),max_relative_error=max(abs(errors)),fraction=w)


def search(eps, split, max_boxes, gap, tag, centered):
    start = time.monotonic()
    gates = Gates.from_curves(*load_series(85))
    nominal = gates.start.copy()
    if centered:
        gates.stop = nominal*1.05
        gates.start = nominal*.95
    moments = StepMoments(gates,split)
    moments.indeterminate = dict(point=0,box=0)
    target = np.flatnonzero(gates.ph)[0]
    root = initial_box(eps,gates)
    def objective(p):
        value = fraction_lp(moments,target,eps,p)
        if np.isfinite(value):
            return value
        return 1+max(0.,moments.optimize(p)-eps)
    local = minimize(objective,[.00043,.012,.053],method='Nelder-Mead',bounds=list(zip(*root)),
                     options={'maxiter':300,'xatol':1e-7,'fatol':1e-7})
    best = fraction_lp(moments,target,eps,local.x,witness=True)
    if best is None:
        raise RuntimeError("No feasible initial witness")
    states = search_boxes(root, max_boxes, gap, lambda lo, hi: fraction_lp(moments, target, eps, lo, hi),
                         best, lambda w: w["fraction"],
                         lambda mid: fraction_lp(moments, target, eps, mid, witness=True), every=128)
    for count, lower, active, best, status in states:
        write_receipt(OUT/(tag+'.json'),dict(centered=centered,eps=eps,split=split,
                      target_nominal_ms=nominal[target],target_open_close_ms=[gates.start[target],gates.stop[target]],
                      boxes_evaluated=count,active_boxes=active,lower=lower,upper=best['fraction'],
                      indeterminate=moments.indeterminate,target_gap=gap,root=root.tolist(),witness=best,elapsed_seconds=time.monotonic()-start,
                      **status,input_sha256={name:hashlib.sha256((OUT/name).read_bytes()).hexdigest()
                                             for name in ('npb-ph-decays.json','npb-df-decays.json')}))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--eps',type=float,default=.20)
    parser.add_argument('--split',type=int,default=2)
    parser.add_argument('--gap',type=float,default=.005)
    parser.add_argument('--boxes',type=int,default=160000)
    parser.add_argument('--tag',default='raw-monotone-fraction')
    parser.add_argument('--centered',action='store_true')
    args=parser.parse_args()
    search(args.eps,args.split,args.boxes,args.gap,args.tag,args.centered)
