"""Lower bounds on encounter-to-photon conversion variability from gated PH and DF."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
import numpy as np
from scipy.optimize import linprog
from theory_lab.npb_photon_balance import integral,load_series,power_interp
from theory_lab.npb_walks import OUT


def interval_problem(ph,df,gates,eps,kbounds=(0,None),gate=.1):
    p=power_interp(gates,ph)
    a=np.array([integral(ph,l,r) for l,r in zip(gates,gates[1:])])
    d=np.array([integral(df,l,r) for l,r in zip(gates,gates[1:])])
    n=len(a)
    h=np.eye(n+1)[:-1]-np.eye(n+1)[1:]
    # k, c_min, c_max, shared PH endpoints
    mat=np.vstack([np.column_stack([(1-eps)*a,(1-eps)*d,np.zeros(n),-h]),
                   np.column_stack([-(1+gate)*(1+eps)*a,np.zeros(n),-(1+gate)*(1+eps)*d,h])])
    bounds=[kbounds,(0,None),(0,None),*zip((1-eps)*p,(1+eps)*p)]
    return mat,bounds


def minimum_span(mat,bounds):
    scale=np.zeros(len(bounds));scale[2]=1.
    objective=np.zeros(len(bounds))
    def fit(ratio):
        row=scale.copy();row[1]=-ratio
        return linprog(objective,A_ub=np.vstack([mat,row]),b_ub=np.zeros(len(mat)+1),bounds=bounds,method="highs")
    if fit(1).success:
        return dict(ratio=1.)
    hi=2.
    while hi<1e7 and not fit(hi).success:
        hi*=2
    if not fit(hi).success:
        # Includes irreconcilable increasing PH in the time window.
        relaxed=linprog(objective,A_ub=mat,b_ub=np.zeros(len(mat)),bounds=bounds,method="highs")
        return dict(ratio=None,variable_nonnegative_feasible=bool(relaxed.success))
    lo=1.
    for _ in range(30):
        mid=(lo+hi)/2
        if fit(mid).success:hi=mid
        else:lo=mid
    v=fit(hi*(1+1e-7)).x
    return dict(ratio=hi,kappa=v[0],minimum_conversion=v[1],maximum_conversion=v[2])


def run():
    out=[]
    for temp in (12,85):
        ph,df=load_series(temp)
        for start in (1.,2.):
            gates=np.geomspace(start,300,10)
            for eps in (.05,.10,.15,.20):
                for k in (None,1/243):
                    mat,bounds=interval_problem(ph,df,gates,eps,(0,None) if k is None else (k,k))
                    out.append(dict(T=temp,start_ms=start,tolerance=eps,k_fixed=k,**minimum_span(mat,bounds)))
    # Synthetic model: per-time conversion brackets can be known without resolving the individual transitions.
    t=np.geomspace(.9,310.,5001)
    df=np.column_stack((t,np.exp(-t/70)))
    k=0.
    from scipy.integrate import cumulative_trapezoid
    c=np.where(t<30,.015,.075)
    p=1.+cumulative_trapezoid((c*df[:,1])[::-1],-t[::-1],initial=0)[::-1]
    ph=np.column_stack([t,p])
    mat,bounds=interval_problem(ph,df,np.array([1,4,10,20,60,100,150,270]),.0001,(k,k),0)
    check=minimum_span(mat,bounds)
    assert 4.9<check["ratio"]<=5.01
    return dict(temperature_runs=out,synthetic=dict(true_ratio=5.,recovered=check))


if __name__=="__main__":
    (OUT/"yield-variation.json").write_text(json.dumps(run(),indent=2,allow_nan=False)+"\n")
