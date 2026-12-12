"""Bound the first raw gate fraction for a flux with limited upward excursions."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import argparse
from theory_lab.box_search import search_boxes
import time

import numpy as np
from scipy.optimize import minimize
from scipy.sparse import csr_matrix, hstack, vstack

from theory_lab.npb_lifetime_gates import raw_gates
from theory_lab.npb_photon_balance import OUT
from theory_lab.npb_rebound import ReboundCells, stable_fraction_lp
from theory_lab.npb_rebound_profile import necessary_box
from theory_lab.npb_step_flux import write_receipt


class Fraction:
    def __init__(self,r,eps,split):
        self.gates=raw_gates(False)
        self.cells=ReboundCells(self.gates,split)
        self.r,self.eps=r,eps
        self.target=np.flatnonzero(self.gates.ph)[0]
        self.shape=self.cells.shape_constraints(r)
        self.count=len(self.cells.h)
        self.indeterminate=0
        self.zero=csr_matrix((2*len(self.gates.value)+2,self.count))

    def lp(self,low,high=None,witness=False):
        cells,eps,i=self.cells,self.eps,self.target
        if high is None:
            lower=upper=cells.columns(low)
        else:
            lower=cells.columns(low,'left')
            upper=cells.columns(high,'right')
        reads=csr_matrix(np.vstack([lower,-upper,lower[i],-upper[i]]))
        n=len(lower)
        factor=np.r_[-(1+eps)*np.ones(n),(1-eps)*np.ones(n),0.,0.]
        linear=hstack([reads,self.zero,factor[:,None]])
        matrix=vstack([linear,hstack([self.shape,csr_matrix((self.shape.shape[0],1))])],format='csr')
        rhs=np.r_[np.zeros(2*n),1.,-1.,np.zeros(self.shape.shape[0])]
        numerator=low[2]*cells.inside[i]*cells.h*cells.scale/self.gates.value[i]
        objective=np.r_[0.,numerator,np.zeros(self.count+1)]
        bounds=[(0,None)]*(2*self.count+1)+[(1/(1+eps),1/(1-eps))]
        sol=stable_fraction_lp(objective,matrix,rhs,bounds,high is not None)
        if sol.status==2:
            return None if witness else np.inf
        if not sol.success:
            self.indeterminate+=1
            if witness:
                return None
            return np.inf if high is None else 0.
        if not witness:
            return sol.fun
        if high is not None:
            raise ValueError('Only fixed parameters yield a witness')
        x=sol.x[:self.count+1]/sol.x[-1]
        f=x[1:]*cells.scale
        errors=lower@x-1
        frac=(numerator@x[1:])/(1+errors[i])
        assert max(abs(errors))<=eps+1e-7 and abs(frac-sol.fun)<1e-7
        assert np.all(f<=(np.minimum.accumulate(f)*self.r)+1e-7)
        return dict(parameters=list(low),fraction=frac,terminal_ph=x[0],
                    max_relative_error=max(abs(errors)),knots_ms=cells.steps.s.tolist(),
                    flux_by_cell=f.tolist())

    def search(self,budget,gap,tag):
        start=time.monotonic()
        root=necessary_box(self.gates,self.eps,self.r)
        if root is None:
            raise ValueError('No admissible parameter box at this tolerance')
        def probe(p):
            v=self.lp(p)
            if np.isfinite(v):
                return v
            return 1+max(0.,self.cells.minimax(p,self.r)-self.eps)
        initial=np.array([.00042,.011,.052])
        fit=minimize(probe,initial,method='Nelder-Mead',bounds=list(zip(*root)),
                     options={'maxiter':300,'xatol':1e-8,'fatol':1e-7})
        best=self.lp(fit.x,witness=True)
        if best is None:
            raise ValueError('Missing feasible anchor')
        states = search_boxes(root, budget, gap, self.lp,
                             best, lambda w: w["fraction"],
                             lambda mid: self.lp(mid, witness=True), every=96)
        for count, lower, active, best, status in states:
            write_receipt(OUT/(tag+'.json'),dict(r=self.r,eps=self.eps,target_open_ms=self.gates.start[self.target],
                          lower=lower,upper=best['fraction'],gap_target=gap,budget=budget,boxes=count,
                          active_boxes=active,elapsed_seconds=time.monotonic()-start,root=root.tolist(),
                          indeterminate=self.indeterminate,**status,witness=best))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--r',type=float,required=True)
    parser.add_argument('--eps',type=float,default=.20)
    parser.add_argument('--split',type=int,default=2)
    parser.add_argument('--gap',type=float,default=.015)
    parser.add_argument('--boxes',type=int,default=40000)
    parser.add_argument('--tag',required=True)
    args=parser.parse_args()
    Fraction(args.r,args.eps,args.split).search(args.boxes,args.gap,args.tag)
