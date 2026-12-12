"""Propagate common and sample-specific thickness errors and calibration of a common lifetime."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
from functools import lru_cache

import numpy as np
from scipy.optimize import brentq, minimize_scalar

from .same_film import RUN
from .thickness_field import Response
from .thickness_optics import Fit,LENGTHS,RUN as THICKNESS,diffusivity


def profile_calibration(data,bias,independent,error,relative=False,nodes=31):
    # The same bias belongs to the whole series. Conditional on it, thickness
    # and scalar PL errors may differ between samples. Scale bias acts on nominal L.
    @lru_cache(maxsize=400)
    def response(offset):
        nominal=np.array(LENGTHS)*(1+offset) if relative else np.array(LENGTHS)+offset
        ls=np.stack((nominal-independent,nominal,nominal+independent))
        return Response(ls.ravel(),384)
    grid=np.unique(np.linspace(-bias,bias,nodes))
    @lru_cache(maxsize=2048)
    def min_ratio(u):
        if u==0:return 1e20
        D=diffusivity(u)
        def objective(offset):
            a,h=response(float(offset)).coefficients(D)
            a,h=a.reshape(3,3),h.reshape(3,3)
            lo=(a/(data+error)-h).min(axis=0)
            hi=(a/(data-error)-h).max(axis=0)
            minhi=min(hi)
            if minhi<=0:return 1e10-minhi
            # raw ratio may fall below one when measurement boxes intersect.
            return max(lo)/minhi
        vals=np.array([objective(x) for x in grid])
        best=min(vals)
        for j in np.flatnonzero((vals[1:-1]<vals[:-2])&(vals[1:-1]<=vals[2:]))+1:
            fit=minimize_scalar(objective,bounds=grid[[j-1,j+1]],method='bounded',
                                options={'xatol':2e-13})
            best=min(best,fit.fun)
        return best
    def bounds(R):
        def residual(u):return min_ratio(u)-R
        # Center is known feasible. Search either side and check for detached islands.
        grid_u=np.linspace(0,1,161)
        vals=np.array([residual(u) for u in grid_u])
        roots=[brentq(residual,a,b,xtol=1e-12) for a,b,fa,fb in zip(grid_u,grid_u[1:],vals,vals[1:])
               if (fa<=0)!=(fb<=0)]
        if len(roots)==0 and abs(residual(.5))<2e-8:return [20.,20.]
        if len(roots)!=2:raise ArithmeticError((R,roots,vals.min()))
        return list(map(diffusivity,roots))
    profiles=[dict(R=R,D=bounds(R)) for R in (1.,1.025,1.05,1.10)]
    return dict(common=bias,individual=independent,loss_error=error,relative=relative,profiles=profiles,
                R40=max(1.,min_ratio(2/3)))


def main():
    original=json.loads((THICKNESS/'profiles.json').read_bytes())
    data=np.array(original['loss'])
    cases=[]
    for b,w,r in ((.1,0.,False),(.05,.05,False),(0.,.1,False),(.01,0.,True)):
        for e in (0.,.001):
            row=profile_calibration(data,b,w,e,r)
            cases.append(row)
            print(b,w,r,e,row['profiles'][0],row['R40'],flush=True)
    # Independently known common k in [a,b]. Steady losses are invariant under
    # scaling all k,D,S by the same factor. The ratio bound on S is invariant too.
    lifetime=[]
    for e in (0.,.001):
        fit=Fit(data,.1,e)
        for rate in ((1.,1.),(.95,1.05),(.90,1.10)):
            for R in (1.,1.05,1.1):
                reduced=fit.domains(R)
                lo=rate[0]*diffusivity(reduced[0][0])
                hi=rate[1]*diffusivity(reduced[-1][1])
                lifetime.append(dict(loss_error=e,k=list(rate),R=R,D=[lo,hi]))
    (RUN/'common-calibration.json').write_text(json.dumps(dict(thickness=cases,rate=lifetime),indent=2)+'\n')

if __name__=='__main__':
    main()
