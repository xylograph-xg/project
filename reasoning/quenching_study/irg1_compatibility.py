"""Post-holdout uniform log-error compatibility of the two published IrG1 traces."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
from functools import lru_cache

import numpy as np
from scipy.optimize import brentq, minimize_scalar
from scipy.special import erfcx

from .ribierre_holdout import log_survival, read
from .same_film import RUN


def minimax(curve, domains):
    grid=np.linspace(*domains,145)
    values=[curve(s) for s in grid]
    choices=[(values[0],grid[0]),(values[-1],grid[-1])]
    for i in range(1,len(grid)-1):
        if values[i-1]>=values[i] and values[i]<values[i+1]:
            sol=minimize_scalar(curve,bounds=(grid[i-1],grid[i+1]),method="bounded",
                                options={"xatol":2e-11})
            choices.append((sol.fun,sol.x))
    return min(choices)


def allowed(curve,x_min,domain,e):
    if curve(x_min)>e:
        return None
    edges=[]
    for edge in domain:
        edges.append(float(np.exp(edge if curve(edge)<=e else brentq(lambda x:curve(x)-e,edge,x_min))))
    return edges


def error_function(traces, D, ref):
    # Scope memoization to one dataset and physical model. Both amplitude
    # conventions use exactly the same residual extrema at a given speed.
    @lru_cache(maxsize=4096)
    def residual_range(i, x):
        t, y = traces[i]
        speed = np.exp(x)
        model = log_survival(t, (5,8)[i], D, speed)
        ref_speed = speed if ref == "same" else float(ref)
        diff = y - (model - log_survival(t, 180., D, ref_speed))
        return float(diff.min()), float(diff.max())

    return residual_range


def contrast(rows,D,ref,free_amplitudes, *, residual_range=None):
    if residual_range is None:
        residual_range = error_function([read(rows,L) for L in (5,8)], D, ref)
    domain=np.log([.001,1e4])

    def error(i,x):
        low, high = residual_range(i, x)
        amp = (high + low)/2 if free_amplitudes else 0.
        return max(abs(low-amp), abs(high-amp)), amp

    opt=[minimax(lambda x:error(i,x)[0],domain) for i in range(2)]
    if ref=='same':
        # If speeds differ the unique reference also needs an assigned speed.
        # Record the shared-speed result only for this reference option.
        independent=None
    else:
        eps=max(v[0] for v in opt)
        boxes=[]
        for e in (.05,.10,.15):
            intervals=[allowed(lambda x:error(i,x)[0],opt[i][1],domain,e) for i in range(2)]
            scatter=None
            if all(j is not None for j in intervals):
                scatter=max(1.,max(j[0] for j in intervals)/min(j[1] for j in intervals))
            boxes.append(dict(log_halfwidth=e,speed_intervals=intervals,min_max_over_min=scatter))
        independent=dict(epsilon=eps,per_film=[
            dict(length=L,epsilon=v,S=np.exp(x),log_amplitude=error(i,x)[1])
            for i,(L,(v,x)) in enumerate(zip((5,8),opt))],boxes=boxes)
    joint=lambda x:max(error(i,x)[0] for i in range(2))
    value,x=minimax(joint,domain)
    return dict(D=None if np.isinf(D) else D,reference=ref,free_amplitudes=free_amplitudes,
                shared=dict(epsilon=value,S=np.exp(x),log_amplitudes=[error(i,x)[1] for i in range(2)]),
                independent=independent)


def early_check():
    # At early time a uniform semi-infinite slab at the reacting wall loses
    # flux S erfcx(S sqrt(t/D)); compare the integrated expansion to the exact slab.
    L,D,S=8.,35.,3.8
    coefficient=4*S*S/(3*L*np.sqrt(np.pi*D))
    records=[]
    for t in (.01,.0025,.000625,.00015625):
        y=np.exp(log_survival(np.array([t]),L,D,S))[0]
        computed=(y-1+S*t/L)/t**1.5
        records.append(dict(time=t,coefficient=coefficient,apparent=computed))
    assert abs(records[-1]['apparent']/coefficient-1)<.006
    return records


def main():
    p=json.loads((RUN/'ribierre-points.json').read_text())
    pub=json.loads((RUN/'external-holdout.json').read_text())['published_TTA_D_approx']
    rows=p['fig3_digitized']['180']
    traces=[read(rows,L) for L in (5,8)]
    results = []
    for D in (pub/2,pub,pub*2,np.inf):
        for ref in (0,4,8,"same"):
            residual_range = error_function(traces,D,ref)
            results.extend(contrast(rows,D,ref,amp,residual_range=residual_range) for amp in (False, True))
    out=dict(fits=results,short_time=early_check(),speed_search_nm_per_us=[.001,1e4],
             note="One common 180 nm reference speed per fit. Independent curve speeds under reference 0,4,8. These are post-holdout diagnostics.")
    (RUN/'irg1-compatibility.json').write_text(json.dumps(out,indent=2,allow_nan=False)+'\n')
    for r in results:
        if r['reference']==4 and r['free_amplitudes']:
            print(r)

if __name__=='__main__':
    main()
