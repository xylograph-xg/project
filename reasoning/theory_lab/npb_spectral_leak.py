"""PH + alpha * DF as a rival explanation for apparent time-varying encounter yield."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
import numpy as np
from scipy.optimize import linprog
from theory_lab.npb_photon_balance import integral,load_series,power_interp
from theory_lab.npb_walks import OUT


def profile(temp,start,eps,kappas):
    ph,df=load_series(temp)
    gates=np.geomspace(start,300,10)
    p=power_interp(gates,ph); f=power_interp(gates,df)
    a=np.array([integral(ph,l,r) for l,r in zip(gates,gates[1:])])
    d=np.array([integral(df,l,r) for l,r in zip(gates,gates[1:])])
    times=np.unique(np.r_[gates,ph[(ph[:,0]>=start)&(ph[:,0]<=300),0],df[(df[:,0]>=start)&(df[:,0]<=300),0]])
    ceiling=np.min((1+eps)*power_interp(times,ph)/((1-eps)*power_interp(times,df)))
    n=len(gates); I=np.eye(n); diff=I[:-1]-I[1:]
    frac=[]; kval=[]
    positive_lower=(1-eps)*p-ceiling*(1+eps)*f
    ceilings=[np.log((1+eps)*p[i]/positive_lower[j])/(gates[j]-gates[i])
              for i in range(n) for j in range(i+1,n) if positive_lower[j]>0]
    if not ceilings:
        raise ValueError("no finite upper bound on the one-body rate")
    kmax=max(0.,min(ceilings))
    cuts=np.unique(np.r_[0.,kappas[(kappas>0)&(kappas<kmax)],kmax])
    for k_low,k_high in zip(cuts,cuts[1:]):
        # Every continuous k within the cell is allowed in this outer relaxation.
        # Variables alpha, c, and corrected PH endpoints. All intensity scales arbitrary.
        mat=np.vstack([np.column_stack([(1-eps)*f,np.zeros(n),I]),
                       np.column_stack([-(1+eps)*f,np.zeros(n),-I]),
                       np.column_stack([-k_low*(1+eps)*d,(1-eps)*d,-diff]),
                       np.column_stack([1.1*k_high*(1-eps)*d,-1.1*(1+eps)*d,diff]),
                       np.column_stack([np.zeros(n-1),(1-eps)*d,-diff])])
        rhs=np.r_[(1+eps)*p,-(1-eps)*p,-k_low*(1-eps)*a,1.1*k_high*(1+eps)*a,np.zeros(n-1)]
        obj=np.zeros(n+2);obj[0]=1
        args=dict(A_ub=mat,b_ub=rhs,bounds=[(0,ceiling)]+[(0,None)]*(n+1),method='highs')
        low=linprog(obj,**args)
        if low.success:
            high=linprog(-obj,**args)
            frac.append([low.fun*f[0]/p[0],-high.fun*f[0]/p[0]])
            kval.extend([k_low,k_high])
    if not frac:
        return dict(feasible=False,k_upper=kmax)
    return dict(feasible=True,k_upper=kmax,min_fraction=min(x[0] for x in frac),
                max_fraction=max(x[1] for x in frac),
                physical_fraction_lower=min(x[0] for x in frac)*(1-eps)/(1+eps),k_range=[min(kval),max(kval)])


def main():
    results=[]
    grid=np.r_[np.arange(0,.05,.00005),1/243]
    for temp in (12,85):
        for start in (1.,2.):
            for eps in (.025,.05,.10,.15):
                results.append(dict(T=temp,start_ms=start,relative_tolerance=eps,
                                    **profile(temp,start,eps,grid)))
    # Exponential DF makes arbitrary mixing collinear with constant conversion.
    t=np.geomspace(1.,300,500)
    b,k,c,alpha=.02,.004,.011,.13
    f=np.exp(-b*t)
    p=.6*np.exp(-k*t)+c/(b-k)*f
    obs=p+alpha*f
    derivative=-k*p-c*f-alpha*b*f
    residual=-derivative-k*obs-(c+alpha*(b-k))*f
    assert max(abs(residual))<1e-15
    return dict(profile=results,k_grid_per_ms=grid.tolist(),degenerate_residual=max(abs(residual)))


if __name__=='__main__':
    (OUT/'spectral-leak.json').write_text(json.dumps(main(),indent=2,allow_nan=False)+'\n')
