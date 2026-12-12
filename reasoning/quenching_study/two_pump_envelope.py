"""Sharp two-pump loss envelope with arbitrary nonnegative killing in the film."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
from functools import lru_cache

import numpy as np
from scipy.linalg import solve_banded
from scipy.optimize import brentq, linprog, minimize_scalar
from scipy.sparse import diags
from scipy.special import roots_legendre

from .pulse_ratio import PAIR
from .same_film import DETECT, RUN, direct, field, intensity
from .thickness_field import cosine_coefficients

QUAD,W=roots_legendre(24)


def shifted(waves,z,reverse):
    f,b,k=waves
    f,b=f*np.exp(1j*k*z),b*np.exp(-1j*k*z)
    return (b,f,k) if reverse else (f,b,k)


class Envelope:
    def __init__(self,L,D,channels=PAIR,modes=192):
        self.L,self.D,self.modes=L,D,modes
        self.waves=[field(L,c) for c in (*channels,DETECT)]
        self.base,self.end=self.optics(0,False)
        _,self.far_end=self.optics(0,True)

    def optics(self,dead,far):
        # Coordinate runs from the absorbing front toward the opposite reflecting wall.
        width=self.L-dead
        if width<=0:
            return np.zeros(2), np.zeros(2)
        start=width if far else dead
        waves=[shifted(f,start,far) for f in self.waves]
        if self.D==0:
            z=width*(QUAD+1)/2
            g1,g2,c=[intensity(f,z) for f in waves]
            baseline=width/2*np.array([W@(g*c) for g in (g1,g2)])
            return baseline,np.zeros(2)
        g1,g2,c=[cosine_coefficients(f,width,self.modes) for f in waves]
        g=np.stack([g1,g2])
        prop=1/(1+self.D*(np.arange(self.modes)*np.pi/width)**2)
        w=prop*c*width/2
        w[0]*=2
        baseline=g @ w
        wall=1/(np.sqrt(self.D)*np.tanh(width/np.sqrt(self.D)))
        return baseline, (g@prop)*(c@prop)/wall

    def dead_loss(self,dead,far):
        steady,reduction=self.optics(dead,far)
        return 1-(steady-reduction)/self.base

    def edge(self,d1,far):
        if d1<=0 or d1>=1:
            return float(np.clip(d1,0.,1.))
        cap=(self.far_end if far else self.end)/self.base
        if d1<=cap[0]:
            return d1*cap[1]/cap[0]
        cut=brentq(lambda z:self.dead_loss(z,far)[0]-d1,0,self.L,xtol=5e-12)
        return self.dead_loss(cut,far)[1]

    def interval(self,d1):
        vals=[self.edge(d1,far) for far in (False,True)]
        return min(vals),max(vals)

    def signed_error(self,observed,error):
        first,second=observed
        # Both envelope edges increase with d1. Propagate the full rectangle.
        low=self.interval(max(0.,first-error))[0]
        high=self.interval(min(1.,first+error))[1]
        return max(low-second-error,second-error-high)


def discrete_lp(L,D,channels,d1,n):
    x=np.linspace(0,L,n); dx=x[1]-x[0]
    w=np.full(n,dx); w[[0,-1]]*=.5
    off=np.full(n-1,-D/dx)
    diag=w+2*D/dx
    diag[[0,-1]]-=D/dx
    stiffness=diags([off,diag,off],[-1,0,1],format='csc')
    band=np.zeros((3,n))
    band[0,1:]=band[2,:-1]=off
    band[1]=diag
    gen=np.stack([w*intensity(field(L,ch),x) for ch in channels])
    c=w*intensity(field(L,DETECT),x)
    norm=gen@solve_banded((1,1),band,c)
    obs=gen/norm[:,None]
    out=[]
    for sign in (-1,1):
        fit=linprog(sign*obs[1],A_ub=stiffness,b_ub=c,A_eq=obs[0:1],b_eq=[1-d1],
                    bounds=(0,None),method="highs")
        if not fit.success:
            raise ValueError(fit.message)
        out.append(1-sign*fit.fun)
    return out


def feasible(L,D,obs,width,err):
    def cost(ell):
        return Envelope(ell,D).signed_error(obs,err)
    if width==0:return cost(L)
    grid=np.linspace(L-width,L+width,5)
    vals=np.array([cost(ell) for ell in grid])
    best=min(vals)
    for j in np.flatnonzero((vals[1:-1]<=vals[:-2])&(vals[1:-1]<vals[2:]))+1:
        opt=minimize_scalar(cost,bounds=(grid[j-1],grid[j+1]),method="bounded")
        best=min(best,opt.fun)
    return best


def project(L,obs,w,e):
    def sep(d):
        return feasible(L,d,obs,w,e)
    # At infinite mixing all normalized losses coincide, even for infinite sink strengths.
    # If y1==y2 is compatible, uniform killing alone attains that common value at D=infinity.
    tail=(abs(obs[0]-obs[1])/2-e)
    ds=np.r_[0.,np.geomspace(.05,1e4,71)]
    vals=[sep(D) for D in ds]
    roots=[brentq(sep,d1,d2) for d1,d2,f,g in zip(ds,ds[1:],vals,vals[1:]) if (f<=0)!=(g<=0)]
    if (tail<=0)!=(vals[-1]<=0):
        raise RuntimeError("Expand the D tail")
    return dict(zero=bool(vals[0]<=0),upper_unbounded=bool(tail<=0),boundaries=roots,
                at_D40=sep(40.))


def main():
    bench=[]
    for L in (5.,10.,15.):
        for D in (0.,2.,20.,80.):
            model=Envelope(L,D)
            for d in (.08,.27,.50,.85):
                calculated=model.interval(d)
                lp=discrete_lp(L,D,PAIR,d,321)
                err=max(abs(np.subtract(calculated,lp)))
                if err>3e-5:raise ArithmeticError((L,D,d,calculated,lp))
                bench.append(err)
    cases=[]
    for L in (5.,10.,15.):
        obs=np.array([direct(L,ch,20.,5.)[2] for ch in PAIR])
        rows=[]
        for width,e in ((0.,0.),(.1,0.),(.1,.001),(.1,.0025),(.1,.005)):
            rows.append(dict(thickness_halfwidth=width,loss_halfwidth=e,**project(L,obs,width,e)))
        cases.append(dict(L=L,observed=obs.tolist(),at_D0=Envelope(L,0.).interval(obs[0]),profile=rows))
    proportional=Envelope(15.,20.,(PAIR[0],PAIR[0])).interval(.3)
    np.testing.assert_allclose(proportional,[.3,.3],atol=1e-10)
    result=dict(validation_cases=len(bench),max_LP_difference=max(bench),rows=cases,proportional=proportional)
    (RUN/'arbitrary-depth.json').write_text(json.dumps(result,indent=2,allow_nan=False)+'\n')
    print("LP",max(bench),"ranges",[(c["L"],c["profile"]) for c in cases])

if __name__=="__main__":
    main()
