"""Two-parameter outer bounds using a decreasing baseline and a bounded deviation."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import argparse
from functools import lru_cache
from theory_lab.box_search import search_boxes
import json
import time

import numpy as np
from scipy.optimize import minimize
from scipy.sparse import csr_matrix, eye, hstack, vstack
from scipy.special import exprel

from theory_lab.npb_lifetime_gates import raw_gates
from theory_lab.npb_photon_balance import OUT
from theory_lab.npb_rebound import stable_fraction_lp
from theory_lab.npb_rebound_profile import necessary_box
from theory_lab.npb_step_flux import StepMoments, write_receipt

TIME_UNIT=5.  # milliseconds, specifies a bijective choice of coordinates only


class Projection:
    def __init__(self,r,eps,split):
        self.g=raw_gates(False)
        self.step=StepMoments(self.g,split)
        self.h=np.diff(self.step.s)
        self.r,self.eps=r,eps
        self.target=np.flatnonzero(self.g.ph)[0]
        self.scale_bounds=necessary_box(self.g,eps,r)
        if self.scale_bounds is None:
            raise ValueError('The staircase relaxation already excludes this case')
        self.cavg=np.triu(np.ones((len(self.h),len(self.h)+1)),k=1)
        self.kernel=lru_cache(maxsize=12)(self._kernel)
        self.failures=dict(box=0,point=0)

    def _kernel(self,k,outer):
        step=self.step
        b,area,curvature=step.kernel(k)
        base=step.direct
        d=step.active*self.h
        if outer:
            # Bernstein middle coefficients of the interval step moment.
            middle=(area[:,:-1]+area[:,1:])/2
            lower=np.c_[area,middle-curvature*self.h**2/4]
            upper=np.c_[area,middle]
            direct=np.c_[base,(base[:,:-1]+base[:,1:])/2]
            # An arbitrary positive slack has two endpoint moment masses per cell.
            slope=(step.u*exprel(k*step.u)-step.v*exprel(k*step.v))/step.width
            slack=np.c_[slope[:,:-1]*self.h,slope[:,1:]*self.h]
            extra=np.c_[d,d]
        else:
            lower=upper=area
            direct=base
            slack=np.diff(area,axis=1)
            extra=d
        return b,np.c_[lower,slack],np.c_[upper,slack],np.c_[direct,extra]

    def arrays(self,k,z,high):
        outer=high is not None
        b,l,_,direct=self.kernel(k,outer)
        b2,_,u,_=self.kernel(high[0] if outer else k,outer)
        z2=high[1] if outer else z
        def mix(area,frac):
            return frac*direct+(1-frac)*area/TIME_UNIT
        lo=np.minimum(mix(l,z),mix(l,z2))
        hi=np.maximum(mix(u,z),mix(u,z2))
        low=np.column_stack([self.g.ph*b,np.where(self.g.ph[:,None],lo,direct)])/self.g.value[:,None]
        upper=np.column_stack([self.g.ph*b2,np.where(self.g.ph[:,None],hi,direct)])/self.g.value[:,None]
        return low,upper,direct

    @lru_cache(maxsize=2)
    def shape(self,outer):
        m=len(self.h)
        c=csr_matrix(self.cavg)
        if outer:
            c=hstack([c,(c[:,:-1]+c[:,1:])/2],format='csr')
        slack=hstack([eye(m),eye(m)]) if outer else eye(m)
        return hstack([csr_matrix((m,1)),-(self.r-1)*c,slack,csr_matrix((m,2))],format='csr')

    def lp(self,p,high=None,witness=False):
        k,z=p
        low,upper,direct=self.arrays(k,z,high)
        e,i,ph=self.eps,self.target,self.g.ph
        # The last two variables are (c*T+ell) / normalized Q_i and 1 / normalized Q_i.
        tags=np.c_[~ph,ph].astype(float)
        rows=np.vstack([np.c_[low,-(1+e)*tags],np.c_[-upper,(1-e)*tags],
                        np.r_[low[i],0,0],np.r_[-upper[i],0,0]])
        matrix=vstack([csr_matrix(rows),self.shape(high is not None)],format='csr')
        rhs=np.r_[np.zeros(2*len(ph)),1.,-1.,np.zeros(len(self.h))]
        obj=np.r_[0.,z*direct[i]/self.g.value[i],0.,0.]
        bounds=[(0,None)]*(len(obj)-1)+[(1/(1+e),1/(1-e))]
        sol=stable_fraction_lp(obj,matrix,rhs,bounds,high is not None)
        if sol.status==2:
            return None if witness else np.inf
        if not sol.success:
            self.failures['box' if high is not None else 'point']+=1
            return 0. if high is not None else (None if witness else np.inf)
        if not witness:
            return sol.fun
        if high is not None:
            raise ValueError('An interval relaxation cannot exhibit a physical curve')
        coef=sol.x[:-2]/sol.x[-1]
        s=sol.x[-2]/sol.x[-1]
        if s<=0:
            return None
        n=len(self.step.s)
        f=(self.cavg@coef[1:n+1]+coef[n+1:])/s
        y=low@coef
        y[~ph]/=s
        w=(z*direct[i]@coef[1:]/self.g.value[i])/y[i]
        assert max(abs(y-1))<=e+1e-7 and abs(w-sol.fun)<1e-7
        assert np.all(f<=self.r*np.minimum.accumulate(f)+1e-6)
        return dict(parameters=[k,(1-z)*s/TIME_UNIT,z*s],fraction=w,terminal_ph=coef[0],
                    max_relative_error=max(abs(y-1)),knots_ms=self.step.s.tolist(),flux_by_cell=f.tolist())

    def search(self,budget,gap,tag):
        r=self.r
        kmax=self.scale_bounds[1,0]
        root=np.array([[0.,0.],[kmax,1.]])
        prior='raw-monotone-fraction' if r==1 else 'fraction-R'+format(r,'g').replace('.','p')
        prior_file=OUT/(prior+'.json')
        best=json.loads(prior_file.read_text())['witness']
        k,c,ell=best['parameters']
        seed=[k,ell/(c*TIME_UNIT+ell)]
        def evaluate(x):
            v=self.lp(x)
            return v if np.isfinite(v) else 2.
        fit=minimize(evaluate,seed,method='Nelder-Mead',bounds=list(zip(*root)),
                     options={'maxiter':240,'fatol':1e-7,'xatol':1e-8})
        candidate=self.lp(fit.x,witness=True)
        if candidate is not None and candidate['fraction']<best['fraction']:
            best=candidate
        start = time.monotonic()
        states = search_boxes(root, budget, gap, self.lp,
                             best, lambda w: w["fraction"],
                             lambda mid: self.lp(mid, witness=True), every=80)
        for loops, lower, active, best, status in states:
            write_receipt(OUT/(tag+'.json'),dict(R=r,eps=self.eps,cells=len(self.h),
                          lower=lower,
                          upper=best['fraction'],boxes=loops,active_boxes=active,
                          failures=self.failures,**status,target_gap=gap,
                          elapsed_seconds=time.monotonic()-start,witness=best))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--r',type=float,required=True)
    parser.add_argument('--split',type=int,default=2)
    parser.add_argument('--eps',type=float,default=.2)
    parser.add_argument('--boxes',type=int,default=14000)
    parser.add_argument('--gap',type=float,default=.006)
    parser.add_argument('--tag',required=True)
    args=parser.parse_args()
    Projection(args.r,args.eps,args.split).search(args.boxes,args.gap,args.tag)
