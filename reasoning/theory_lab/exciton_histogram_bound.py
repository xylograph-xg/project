"""Fixed energy histograms with divisible microstates: dual and primal certificates."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np
from scipy.optimize import linprog, minimize
from scipy.special import ndtr

from theory_lab.exciton_basin_network import OUT
from theory_lab.exciton_equilibrium_order import eq


def bounds(e,pi,q,details=False):
    n=len(pi)
    f=q/pi
    ii,jj=np.triu_indices(n,1)
    w=(e[ii]-e[jj])*(f[ii]-f[jj])
    ii,jj,w=ii[w>0],jj[w>0],w[w>0]
    sqrt_w=np.sqrt(w)
    scale=max(sqrt_w)
    demand=sqrt_w/scale
    inc=np.zeros((len(w),n));rows=np.arange(len(w))
    inc[rows,ii]=1.;inc[rows,jj]=1.
    res=minimize(lambda u:pi@(u*u),np.ones(n),jac=lambda u:2*pi*u,
                 constraints=[dict(type='ineq',fun=lambda u:inc@u-demand,jac=lambda u:inc)],
                 bounds=[(0.,None)]*n,method='SLSQP',options=dict(ftol=1e-13,maxiter=1000))
    if not res.success:raise ValueError(res.message)
    prices=scale*np.maximum(res.x,0)
    # Inflate dual feasibility, then construct a separately feasible allocation with max-flow-like LP.
    prices+=max(0.,float(np.max(sqrt_w-prices[ii]-prices[jj])))/2+1e-13*scale
    frac=prices[jj]/(prices[ii]+prices[jj])
    alloc=np.zeros((n,len(w)));alloc[ii,rows]=frac;alloc[jj,rows]=1-frac
    costs=frac*(1-frac)*w
    lp=linprog(-costs,A_ub=alloc,b_ub=pi,bounds=(0,None),method='highs')
    assert lp.success
    weights=np.maximum(0,lp.x)
    feasibility=np.max((alloc@weights)/pi)
    weights/=max(1.,feasibility)
    initial=(q-pi)@e
    lower=float(initial-pi@(prices**2))
    upper=float(initial-costs@weights)
    out=dict(states=n,initial=float(initial),min_range=[lower,upper],dual_gap=upper-lower)
    assert upper>=lower-1e-12
    if details:
        out.update(prices=prices.tolist(),edges=[[int(i),int(j),float(t),float(a)] for i,j,t,a in
                    zip(ii,jj,weights,frac) if t>1e-10])
        # Independently construct the expanded conditional-equilibrium sample.
        totals=pi-alloc@weights
        post=totals*f
        for i,j,t,a in zip(ii,jj,weights,frac):
            factor=a*f[i]+(1-a)*f[j]
            post[i]+=t*a*factor;post[j]+=t*(1-a)*factor
        assert abs(post.sum()-1)<1e-10 and abs((post-pi)@e-upper)<1e-10
        out['recovered_population']=post.tolist()
    return out


def gaussian_grid(n,x):
    edges=np.r_[-np.inf,np.linspace(-3.5,3.5,n-1),np.inf]
    p=np.diff(ndtr(edges))
    phi=np.exp(-edges**2/2)/np.sqrt(2*np.pi)
    e=-np.diff(phi)/p
    q=p*np.exp(x*e);q/=q.sum()
    return bounds(e,p,q)


if __name__=='__main__':
    e=np.array([0.,1.,2.]);pi=eq(e,1.);q=np.ones(3)/3
    levels=bounds(e,pi,q,True)
    rng=np.random.default_rng(814593)
    checks=[]
    for _ in range(150):
        e=np.sort(rng.uniform(size=rng.integers(4,14)))
        pi=rng.dirichlet(np.full(len(e),3.))
        f=np.exp(rng.uniform(.05,3)*e);q=pi*f/(pi@f)
        checks.append(bounds(e,pi,q)['dual_gap'])
    grid=[dict(n=n,x=x,result=gaussian_grid(n,x)) for n in (6,12,24,36)
          for x in (.3,1.)]
    assert max(checks)<2e-6
    out=dict(three_levels=levels,random_histograms=len(checks),max_gap=max(checks),gaussian_bins=grid)
    (OUT/'histograms.json').write_text(json.dumps(out,indent=2,allow_nan=False)+'\n')
