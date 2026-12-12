"""Test a single-depth sink with gain-invariant 2x2 absolute PL deficits."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np
from scipy.linalg import solve_banded
from scipy.optimize import brentq

from .same_film import DETECT,RUN,Film,field,intensity

PAIR=((405,45),(473,60))
COLORS=tuple((nm,ang) for nm in (500,520,540,560) for ang in (0,30,60))


def slope_bounds(L,channels):
    """Bound the log ratio derivative between the sampled optical nodes by a curvature ceiling."""
    z=np.linspace(0,L,401)
    dz=z[1]-z[0]
    slopes=[]
    curv=0.
    for ch in channels:
        f,b,w=field(L,ch)
        plus=f*np.exp(1j*w*z)
        minus=b*np.exp(-1j*w*z)
        E=plus+minus
        prime=1j*w*(plus-minus)
        max_prime=abs(w)*(max(abs(plus))+max(abs(minus)))
        min_E=min(abs(E))-dz*max_prime/2
        if min_E<=0:
            raise ValueError("Standing wave crosses zero in enclosure")
        curv+=2*(abs(w)**2+(max_prime/min_E)**2)
        slopes.append(2*(prime/E).real)
    ratio=slopes[1]-slopes[0]
    margin=curv*dz/2+1e-12
    return [float(min(ratio)-margin),float(max(ratio)+margin)]


def kernel(L,D,n,source,detectors,sink):
    """Finite-volume weak form, with point masses and a trapezoidal volume measure."""
    x=np.linspace(0.,L,n)
    dx=x[1]-x[0]
    measure=np.full(n,dx)
    measure[[0,-1]]*=.5
    band=np.zeros((3,n))
    band[0,1:]=band[2,:-1]=-D/dx
    band[1]=measure+2*D/dx
    band[1,[0,-1]]-=D/dx
    def profiles(pair):
        a=np.column_stack([intensity(field(L,ch),x) for ch in pair])
        return measure[:,None]*a/(measure@a/L)[None,:]
    G,C=profiles(source),profiles(detectors)
    n0=solve_banded((1,1),band,G)
    h0=solve_banded((1,1),band,C)
    baseline=G.T@h0
    q=sink(x,measure)
    band[1]+=q
    hq=solve_banded((1,1),band,C)
    deficit=n0.T@(q[:,None]*hq)
    np.testing.assert_allclose(deficit,baseline-G.T@hq,atol=3e-9,rtol=1e-8)
    return x,n0,hq,deficit,baseline, C[:,1]/C[:,0]


def point(z_weights):
    def distribution(x,m):
        q=np.zeros_like(x)
        for rel,S in z_weights:
            j=round(rel*(len(x)-1))
            q[j]+=S
        return q
    return distribution


def describe(L,detectors,sink,n=401):
    x,n0,hq,dark,baseline,c_ratio=kernel(L,20.,n,PAIR,detectors,sink)
    cr=dark[1,1]*dark[0,0]/(dark[1,0]*dark[0,1])
    logcr=np.log(cr)
    loss=dark/baseline
    shot_var=np.sum((2-loss)/loss**2)
    contrast=abs(logcr)
    # Reverse one detector if needed. Let K be the cross ratio >=1, t=sqrt(K).
    # For responses X spanning ratio r and detector ratio Y spanning at most s,
    # sqrt(K)<=(1+sqrt(r*s))/(sqrt(r)+sqrt(s)).
    spread_c=max(c_ratio)/min(c_ratio)
    t=np.exp(contrast/2)
    v=np.sqrt(spread_c)
    log_x=n0[:,1]/n0[:,0]
    log_x=np.log(log_x)
    # Invert the ratio bound and bound the maximum swing of log X within any interval of N nodes.
    width=0.
    if contrast>1e-12:
        if v<=t:
            raise ArithmeticError("Observed cross ratio exceeds optical range")
        required=2*np.log((t*v-1)/(v-t))
        for shift in range(1,n):
            if np.max(abs(log_x[shift:]-log_x[:-shift]))>=required:
                width=x[shift-1]
                break
    return dict(log_cross_ratio=logcr,loss=loss.tolist(),support_width_lower_grid_nm=width,
                max_relative_deficit_error=np.tanh(contrast/4),
                equal_baseline_counts_for_1p96_sigma=(1.96**2*shot_var/logcr**2 if contrast>1e-12 else None))


def upper_D(L,ratio):
    def numerator(D):
        _,_,n=Film(L,PAIR).coefficients(D)
        return n[1]/n[0]-ratio
    if numerator(np.inf)>=0:
        return None
    return brentq(numerator,.02,1e6)


def main():
    dev=[]
    two=point([(0.,2.5),(1.,2.5)])
    for ch in COLORS:
        if ch==DETECT:continue
        order=slope_bounds(10.,(DETECT,ch))
        row=describe(10.,(DETECT,ch),two)
        dev.append(dict(channel=ch,order=order,log_cross_ratio=row["log_cross_ratio"]))
    dev.sort(key=lambda x:abs(x["log_cross_ratio"]),reverse=True)
    selected=tuple(dev[0]["channel"])
    detectors=(DETECT,selected)
    cases=[]
    for L in (10.,5.,15.):
        scenarios={"left_only":point([(0,5.)]),"interior_only":point([(.4,5.)]),
                   "two_ends":two,"central_pair":point([(.4,2.5),(.6,2.5)]),
                   "uniform":lambda x,m:5*m/L}
        results={key:describe(L,detectors,sink) for key,sink in scenarios.items()}
        assert all(abs(results[k]["log_cross_ratio"])<2e-12 for k in ("left_only","interior_only"))
        refined=describe(L,detectors,two,801)
        assert abs(refined["log_cross_ratio"]-results["two_ends"]["log_cross_ratio"])<1e-7
        _,_,n0=Film(L,PAIR).coefficients(20.)
        q_obs=n0[1]/n0[0]
        actual=[]
        # More weakly constrained case: true thickness unknown within +/-0.1 nm.
        for err in (0.,.001,.005,.01):
            upper=[upper_D(t,q_obs/(1+err)) for t in np.linspace(L-.1,L+.1,17)]
            best=None if None in upper else max(upper)
            actual.append(dict(relative_halfwidth=err,max_D=best))
        cases.append(dict(length=L,source_order=slope_bounds(L,PAIR),detector_order=slope_bounds(L,detectors),
                          scenarios=results,unknown_support_upper=actual))
    proportional=describe(15.,(DETECT,DETECT),two)
    assert abs(proportional['log_cross_ratio'])<1e-12
    result=dict(ranking=dev,detector=selected,cases=cases,repeated_detector=proportional)
    (RUN/'depth-support.json').write_text(json.dumps(result,indent=2,allow_nan=False)+'\n')
    print(selected,[(x['length'],x['scenarios']['two_ends'],x['unknown_support_upper']) for x in cases])

if __name__=="__main__":
    main()
