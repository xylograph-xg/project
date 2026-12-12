"""Bare versus capped crossover predictions and a variance test for a fixed-depth surface layer."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import itertools
import json
import numpy as np
from scipy.optimize import linprog
from theory_lab.npb_walks import OUT

KB=.08617333262
C=.67


def paired(rows):
    def crossing(sig1,sig0,tau1,tau0):
        offset=np.log(tau1/tau0)
        slope=(C/KB)**2*(sig1**2-sig0**2)
        return float(np.sqrt(-slope/offset)) if offset*slope<0 else None
    out=[]
    for h in [13,25,40,80,120,250]:
        par=[next(r for r in rows if r["nominal_nm"]==h and r["panel"]==obs and r["film"]==film)
             for obs in ["sigma","tau"] for film in ["capped","bare"]]
        med=[p["marker"] for p in par]
        corners=list(itertools.product(*[(p["lower"],p["upper"]) for p in par]))
        cross=[crossing(*v) for v in corners]
        def ratio(t,v):
            sc,sb,tc,tb=v
            return tc/tb*np.exp((C/(KB*t))**2*(sc**2-sb**2))
        pred={}
        for t in (90,110,130,140,155,180,225,293):
            r=[ratio(t,c) for c in corners]
            pred[t]=dict(center=ratio(t,med),lower=min(r),upper=max(r))
        out.append(dict(thickness_nm=h,central_K=crossing(*med),
                        guaranteed=all(v is not None for v in cross) and
                        all(np.sign(c[2]-c[3])==np.sign(med[2]-med[3]) and
                            np.sign(c[0]-c[1])==np.sign(med[0]-med[1]) for c in corners),
                        all_corner_limits_K=[min(v for v in cross if v is not None),
                                             max(v for v in cross if v is not None)] if any(v is not None for v in cross) else None,
                        ratios=pred))
    return out


def critical_bars(rows,common_surface_mean):
    # x=13nm/d. Shared bulk variance, film-dependent linear and negative quadratic terms.
    sub=[r for r in rows if r["panel"]=="sigma"]
    mat=[]
    for row in sub:
        x=13/row["nominal_nm"];j=1 if row["film"]=="bare" else 3
        v=np.zeros(5);v[0]=1;v[j]=x;v[j+1]=-x*x;mat.append(v)
    y=np.array([r["marker"] for r in sub])
    lo=np.array([r["lower"] for r in sub]);hi=np.array([r["upper"] for r in sub])
    mat=np.array(mat)
    # At x=1 the effective surface population has nonnegative variance.
    surface=np.array([[1,1,-1,0,0],[1,0,0,1,-1]])
    def fit(factor):
        left=(y-factor*(y-lo)).clip(min=0)**2;right=(y+factor*(hi-y))**2
        return linprog(np.zeros(5),A_ub=np.vstack([mat,-mat,-surface]),
                       b_ub=np.r_[right,-left,[0,0]],
                       bounds=[(0,None),(None,None),(0,0 if common_surface_mean else None),
                               (None,None),(0,0 if common_surface_mean else None)],method='highs')
    a,b=0.,4.
    assert fit(b).success
    for _ in range(36):
        m=(a+b)/2
        if fit(m).success:b=m
        else:a=m
    best=fit(b+1e-6).x
    return dict(minimum_bar_factor=b,bulk_sigma=np.sqrt(best[0]),parameters=best.tolist())


if __name__=="__main__":
    raw=json.loads((OUT/"npb-film-pairs.json").read_bytes())
    data=dict(crossover=paired(raw),surface_common_mean=critical_bars(raw,True),
              surface_shifted_mean=critical_bars(raw,False))
    (OUT/"film-response.json").write_text(json.dumps(data,indent=2,allow_nan=False)+"\n")
