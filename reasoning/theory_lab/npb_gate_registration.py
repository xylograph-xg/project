"""Independent timing-label errors in the monotone finite-gate first-fraction bound."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import argparse
from theory_lab.box_search import search_boxes
import json
import time

import numpy as np
from scipy.optimize import minimize
from scipy.special import exprel

from theory_lab.npb_flux_fraction import fraction_lp
from theory_lab.npb_lifetime_gates import raw_gates
from theory_lab.npb_monotone_gates import monotone_problem, solve
from theory_lab.npb_photon_balance import OUT
from theory_lab.npb_raw_gates import Gates
from theory_lab.npb_rebound_profile import gate_arrays
from theory_lab.npb_step_flux import StepMoments, primitive, write_receipt


class Timing:
    def __init__(self,delta,fix=None,split=1):
        raw=raw_gates(False)
        self.delta=delta
        self.gates=raw
        self.n=n=len(raw.ph)
        self.target=np.flatnonzero(raw.ph)[0]
        self.early,self.late=raw.start*(1-delta),raw.start*(1+delta)
        if fix is not None:
            self.early[self.target]=self.late[self.target]=raw.start[self.target]*(1+fix)
        starts=np.r_[self.early,self.late]
        full=Gates(starts,starts*1.1,np.tile(raw.ph,2),np.tile(raw.value,2))
        self.steps=StepMoments(full,split)
        self.direct=self.steps.direct[n:]
        self.s=self.steps.s
        self.indeterminate=dict(point=0,box=0)

    def envelope(self,low,high=None):
        lower,upper=self.steps.envelope(low,high)
        return lower[self.n:],upper[:self.n]

    def curves(self,t,params,coef):
        k,c,ell=params
        a=t[:,None];b=1.1*a
        left=np.maximum(0.,self.s-a)
        right=np.maximum(0.,self.s-b)
        d=(left-right)/(b-a)@coef[1:]
        p=c*((primitive(left,k)-primitive(right,k))/(b-a)@coef[1:])
        p+=coef[0]*np.exp(k*(self.s[-1]-b[:,0]))*exprel(k*(b-a)[:,0])
        return p+ell*d,d

    def witness(self,params,eps):
        target=self.target
        if self.early[target]!=self.late[target]:
            raise ValueError('A target gate must be fixed to exhibit its fraction')
        coef=fraction_lp(self,target,eps,params,coefficients=True)
        if coef is None:
            return None
        a,b=self.early.copy(),self.late.copy()
        def read(t):
            q,d=self.curves(t,params,coef)
            return np.where(self.gates.ph,q,d)
        for _ in range(40):
            t=(a+b)/2
            too_high=read(t)>self.gates.value
            a[too_high]=t[too_high]
            b[~too_high]=t[~too_high]
        t=(a+b)/2
        q,d=self.curves(t,params,coef)
        err=max(abs(np.where(self.gates.ph,q,d)/self.gates.value-1))
        w=params[2]*d[target]/q[target]
        assert err<eps+1e-7 and min(np.diff(t[self.gates.ph]))>0 and min(np.diff(t[~self.gates.ph]))>0
        selected=coef[1:]>0
        return dict(fraction=w,max_relative_error=err,parameters=list(params),terminal_ph=coef[0],
                    steps_ms=self.s[selected].tolist(),step_heights=coef[1:][selected].tolist(),
                    chosen_opens_ms=t.tolist(),target_open_ms=t[target])


def profile(delta,eps,budget,gap,tag):
    full=Timing(delta)
    target=full.target
    data=monotone_problem(*gate_arrays(full.gates),eps,label_error=delta)
    bounds=[]
    for i in range(3):
        obj=np.zeros(len(data[-1]))
        obj[i]=1.
        bounds.append([max(0.,solve(data,obj).fun-1e-8),-solve(data,-obj).fun+1e-8])
    root=np.array(bounds).T
    anchor=json.loads((OUT/'raw-monotone-fraction.json').read_text())['witness']['parameters']
    best=None
    for fix in (0.,-delta,delta):
        model=Timing(delta,fix)
        def objective(p):
            z=fraction_lp(model,target,eps,p)
            return z if np.isfinite(z) else 2.
        fit=minimize(objective,anchor,method='Nelder-Mead',bounds=list(zip(*root)),
                     options={'maxiter':200,'xatol':1e-7,'fatol':1e-7})
        w=model.witness(fit.x,eps)
        if w is not None and (best is None or w['fraction']<best['fraction']):
            best=w
    if best is None:
        raise RuntimeError('No feasible registration witness')
    start = time.monotonic()
    p,d=gate_arrays(full.gates)
    states = search_boxes(root, budget, gap, lambda lo, hi: fraction_lp(full, target, eps, lo, hi),
                         best, lambda w: w["fraction"])
    for count, lower, active, best, status in states:
        write_receipt(OUT/(tag+'.json'),dict(delta_label=delta,eps=eps,split=1,
                      fractional_target_gap=gap,lower=lower,
                      upper=best['fraction'],root=root.tolist(),witness=best,
                      boxes=count,active_boxes=active,**status,indeterminate=full.indeterminate,
                      same_label_pair_relative_displacement={
                          'median_PH_over_DF':np.median(p[:,0]/d[:,0]),
                          'maximum_PH_over_DF':max(p[:,0]/d[:,0]),
                          'minimum_joint_delta_to_align_every_pair':max((p[:,0]-d[:,0])/(p[:,0]+d[:,0]))},
                      elapsed_seconds=time.monotonic()-start))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--delta',type=float,required=True)
    parser.add_argument('--eps',type=float,default=.20)
    parser.add_argument('--boxes',type=int,default=45000)
    parser.add_argument('--gap',type=float,default=.015)
    parser.add_argument('--tag',required=True)
    args=parser.parse_args()
    profile(args.delta,args.eps,args.boxes,args.gap,args.tag)
