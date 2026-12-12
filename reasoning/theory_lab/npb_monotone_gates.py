"""Integral bounds based only on monotonicity of the gated signals and raw markers."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np
from scipy.optimize import linprog

from theory_lab.npb_marker_balance import bracket
from theory_lab.npb_photon_balance import OUT, load_series


def bounds_at(series, times, eps, rebound=1., label_error=0.):
    t, y = series.T
    lower = np.maximum.accumulate(((1-eps)*y)[::-1])[::-1]
    upper = np.minimum.accumulate((1+eps)*y)
    after = np.searchsorted(t*(1-label_error), times, side='left')
    before = np.searchsorted(t*(1+label_error), times, side='right')-1
    if np.any(after >= len(t)) or np.any(before < 0):
        raise ValueError("Monotone envelope needs bracketing observations")
    lo = lower[after]/rebound
    hi = upper[before]*rebound
    exact = (label_error==0.) & (t[after]==times)
    lo[exact] = np.maximum(lo[exact],(1-eps)*y[after[exact]])
    hi[exact] = np.minimum(hi[exact],(1+eps)*y[after[exact]])
    return lo, hi


def monotone_problem(ph, df, eps, cap=1., target=None, gate_ratio=.10, rebound=1., label_error=0.):
    grid = np.unique(np.r_[ph[:,0],df[:,0]])
    if label_error:
        grid = np.unique(np.r_[grid*(1-label_error),grid*(1+label_error)])
    grid = grid[(grid>=max(ph[0,0],df[0,0])*(1+label_error)) &
                (grid<=min(ph[-1,0],df[-1,0])*(1-label_error))]
    if target is None:
        target = grid[0]
    if target < grid[0] or target > grid[-1]:
        raise ValueError("Target outside common support")
    grid = np.unique(np.r_[grid,target])
    j = np.flatnonzero(grid==target)[0]
    qlo,qhi = bounds_at(ph,grid,eps,rebound,label_error)
    flo,fhi = bounds_at(df,grid,eps,rebound,label_error)
    if np.any(qlo>qhi) or np.any(flo>fhi):
        return None
    gaps = np.diff(grid)
    inner = (grid[:-1]+grid[1:])/2
    alo,ahi = [gaps*x for x in bounds_at(ph,inner,eps,rebound,label_error)]
    dlo,dhi = [gaps*x for x in bounds_at(df,inner,eps,rebound,label_error)]
    ellmax = min(np.min(qhi/flo),cap*qhi[j]/flo[j])
    lower_p = qlo-ellmax*fhi
    valid = np.flatnonzero(lower_p>0)
    rates = [np.log(qhi[:i]/lower_p[i])/(grid[i]-grid[:i])
             for i in valid if i>0]
    if not rates:
        raise ValueError("Unable to bound the rate")
    kmax = min(r.min() for r in rates)
    unit = np.eye(len(grid))
    drop = unit[:-1] - unit[1:]
    # k, c, ell, k*ell, corrected PH endpoints
    n = len(grid)
    stretch = 1+gate_ratio
    a = np.vstack([
        np.c_[np.zeros((n,2)),flo,np.zeros(n),unit],
        np.c_[np.zeros((n,2)),-fhi,np.zeros(n),-unit],
        np.c_[alo,dlo,np.zeros(n-1),-dhi,-drop],
        np.c_[-stretch*ahi,-stretch*dhi,np.zeros(n-1),stretch*dlo,drop],
        np.c_[np.zeros(n-1),dlo,np.zeros((n-1,2)),-drop],
        np.r_[0.,0.,(1-cap)*flo[j],0.,-cap*unit[j]],
        np.r_[0.,0.,0.,0.,-unit[j]],
        np.r_[-ellmax,0.,0.,1.,np.zeros(n)],
        np.r_[0.,0.,-kmax,1.,np.zeros(n)],
        np.r_[ellmax,0.,kmax,-1.,np.zeros(n)]])
    b = np.r_[qhi,-qlo,np.zeros(3*(n-1)),0.,-(1-cap)*qlo[j],0.,0.,kmax*ellmax]
    bounds = [(0,kmax),(0,None),(0,ellmax),(0,None)]+[(0,None)]*n
    return a,b,bounds


def solve(data, objective=None):
    if data is None:
        return None
    a,b,bounds = data
    obj = np.zeros(len(bounds)) if objective is None else objective
    sol = linprog(obj,A_ub=a,b_ub=b,bounds=bounds,method='highs',
                  options={'primal_feasibility_tolerance':1e-9})
    if sol.status not in (0,2):
        raise RuntimeError(sol.message)
    return sol if sol.success else None


def run():
    ph,df = load_series(85)
    ph = ph[(ph[:,0]>=1)&(ph[:,0]<=300)]
    df = df[(df[:,0]>=1)&(df[:,0]<=300)]
    output = []
    p,f=ph,df
    def succeeds(tol):
        return solve(monotone_problem(p,f,tol)) is not None
    threshold = bracket(succeeds,.03,.23)
    rows = []
    for eps in (.10,.15,.20):
        if not succeeds(eps):
            rows.append(dict(eps=eps,feasible=False))
            continue
        def passes(cap):
            return solve(monotone_problem(p,f,eps,cap)) is not None
        cap = [0.,0.] if passes(0.) else bracket(passes,0.,1.)
        data = monotone_problem(p,f,eps)
        param = []
        for i in range(3):
            obj=np.zeros(len(data[-1]));obj[i]=1
            param.append([solve(data,obj).fun,-solve(data,-obj).fun])
        rows.append(dict(eps=eps,feasible=True,minimum_cap=cap,k_c_ell_ranges=param))
    output.append(dict(raw_PH=len(p),raw_DF=len(f),common_start=max(p[0,0],f[0,0]),
                       common_end=min(p[-1,0],f[-1,0]),threshold=threshold,profiles=rows))
    return output


if __name__=='__main__':
    (OUT/'monotone-gates.json').write_text(json.dumps(run(),indent=2,allow_nan=False)+'\n')
