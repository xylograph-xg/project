"""Raw gated response of a DF flux with a bounded multiplicative upward excursion."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np
from scipy.optimize import OptimizeResult, linprog
from scipy.sparse import bmat, csr_matrix, diags, eye, hstack, vstack
from scipy.special import exprel

from theory_lab.npb_photon_balance import OUT, load_series
from theory_lab.npb_raw_gates import Gates
from theory_lab.npb_step_flux import StepMoments



def stable_fraction_lp(objective,matrix,rhs,bounds,screen):
    """Use a feasible phase-I LP before treating a numerically fragile box as excluded."""
    options={'primal_feasibility_tolerance':1e-9,'dual_feasibility_tolerance':1e-9}
    if screen:
        softened=hstack([matrix,-np.ones((matrix.shape[0],1))],format='csr')
        phase=linprog(np.r_[np.zeros(len(objective)),1.],A_ub=softened,b_ub=rhs,
                      bounds=[*bounds,(0,None)],method='highs',options=options)
        if phase.success and phase.fun>2e-7:
            dual=rhs@phase.ineqlin.marginals
            for (lo,hi),a,b in zip([*bounds,(0,None)],phase.lower.marginals,phase.upper.marginals):
                if lo is not None:
                    dual+=lo*a
                if hi is not None:
                    dual+=hi*b
            if dual>1e-7 and abs(phase.fun-dual)<1e-7:
                return OptimizeResult(status=2,success=False,message='Positive phase-I primal and dual values')
    sol=linprog(objective,A_ub=matrix,b_ub=rhs,bounds=bounds,method='highs',options=options)
    if sol.status not in (0,2):
        sol=linprog(objective,A_ub=matrix,b_ub=rhs,bounds=bounds,method='highs-ipm',
                    options={'presolve':False,'ipm_optimality_tolerance':1e-9})
    return sol


class ReboundCells:
    def __init__(self, gates, split):
        self.steps=StepMoments(gates,split)
        self.gates=gates
        self.h=np.diff(self.steps.s)
        self.inside=gates.membership(self.steps.s)/self.steps.width
        middle=(self.steps.s[:-1]+self.steps.s[1:])/2
        # Invertible change of LP units only. Does not constrain the cell averages.
        self.scale=np.exp(np.interp(np.log(middle),np.log(gates.start[~gates.ph]),
                                    np.log(gates.value[~gates.ph])))
        m=len(self.h)
        self.unit=eye(m,format='csr')
        self.monotone=diags([-np.ones(m-1),self.scale[1:]/self.scale[:-1]],[0,1],shape=(m-1,m))
        self.shape_cache={}

    def columns(self, params, endpoint=None):
        k,c,leak=params
        steps=self.steps
        b,area,_=steps.kernel(k)
        if endpoint is None:
            photo=np.diff(area,axis=1)
        else:
            slope=(steps.u*exprel(k*steps.u)-steps.v*exprel(k*steps.v))/steps.width
            photo=self.h*(slope[:,:-1] if endpoint=='left' else slope[:,1:])
        measured=self.gates
        direct=self.inside*self.h
        m=np.where(measured.ph[:,None],c*photo+leak*direct,direct)
        return np.c_[measured.ph*b,m*self.scale]/measured.value[:,None]

    def shape_constraints(self, r):
        if r not in self.shape_cache:
            u=self.unit
            z=csr_matrix((len(self.h),1))
            zm=csr_matrix((len(self.h)-1,len(self.h)+1))
            self.shape_cache[r]=vstack([hstack([z,-u,u]),hstack([z,u,-r*u]),
                                        hstack([zm,self.monotone])],format='csr')
        return self.shape_cache[r]

    def minimax(self, params, r, high=None, witness=False):
        if high is None:
            lower=upper=self.columns(params)
        else:
            lower=self.columns(params,'left')
            upper=self.columns(high,'right')
        n=len(self.gates.value)
        m=len(self.h)
        data=hstack([csr_matrix(np.vstack([lower,-upper])),csr_matrix((2*n,m)),
                     -np.ones((2*n,1))])
        shape=self.shape_constraints(r)
        all_rows=vstack([data,hstack([shape,csr_matrix((shape.shape[0],1))])],format='csr')
        result=linprog(np.r_[np.zeros(2*m+1),1.],A_ub=all_rows,
                       b_ub=np.r_[np.ones(n),-np.ones(n),np.zeros(shape.shape[0])],
                       method='highs',options={'primal_feasibility_tolerance':1e-9,
                                              'dual_feasibility_tolerance':1e-9})
        if not result.success:
            raise RuntimeError(result.message)
        if not witness:
            return result.fun
        if high is not None:
            raise ValueError('Outer bounds do not supply a physical history')
        x=result.x[:1+m]
        f=x[1:]*self.scale
        prefix=np.minimum.accumulate(f)
        if np.any((prefix<1e-13)&(f>1e-9)):
            raise ValueError("Unbounded upward excursion")
        ratio=np.divide(f,prefix,out=np.ones_like(f),where=prefix>1e-13)
        i=ratio.argmax()
        err=lower@x-1
        assert max(ratio)<=r+2e-5 and max(abs(err))<=result.fun+1e-7
        return dict(tolerance=max(abs(err)),upward_excursion=max(ratio),parameters=list(params),
                    terminal_ph=x[0],worst_upward_cell=[self.steps.s[i],self.steps.s[i+1]],
                    knots_ms=self.steps.s.tolist(),flux_by_cell=f.tolist())


if __name__=='__main__':
    cells=ReboundCells(Gates.from_curves(*load_series(85)),1)
    ref=json.loads((OUT/'step-flux.json').read_text())['witness']['parameters']
    profiles=[]
    for r in (1.,1.1,1.25,1.5,1.75,2.,3.,5.,10.,20.):
        result=cells.minimax(ref,r,witness=True)
        profiles.append(dict(cap=r,**result))
    (OUT/'bounded-rebound.json').write_text(json.dumps(profiles,indent=2,allow_nan=False)+'\n')
