"""What a crossed-asymptote DF measurement observes in a distribution of local turnover times."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
import numpy as np
from scipy.optimize import brentq
from theory_lab.npb_thermal_mixtures import axis
from theory_lab.npb_walks import OUT

A=.96
P=2-A


def effective(taus,weights,early,late):
    early_amp=np.dot(weights,(1+early/taus)**-P)
    late_terms=weights*(taus/(1+taus/late))**P
    inferred=(late_terms.sum()/early_amp)**(1/P)
    true=np.dot(weights,taus**P)**(1/P)
    bounds=[(1+early/taus.max())/(1+taus.max()/late),
            (1+early/taus.min())/(1+taus.min()/late)]
    assert bounds[0]-1e-12<=inferred/true<=bounds[1]+1e-12
    # Independent forward response at both gates.
    def intensity(t):
        return sum(weights*t**-A*(1+t/taus)**-P)
    check=(late**2*intensity(late)/(early**A*intensity(early)))**(1/P)
    assert abs(check/inferred-1)<1e-12
    return float(inferred),float(late_terms[-1]/late_terms.sum()),float(true)


def run():
    pairs=json.loads((OUT/"npb-film-pairs.json").read_bytes())
    def observed(f,q):
        return next(s["marker"] for s in pairs if s["film"]==f and s["panel"]==q and s["nominal_nm"]==13)
    scale=np.array([30.,observed("bare","sigma"),50.])
    t0=observed("bare","tau")*1e-6 # ns to ms
    a,b=axis([293,155])
    z=np.exp(P*(b-a)*scale**2)
    wh=(z[1]-z[0])/(z[2]-z[0])
    def functions(mix):
        # Convert anchor-weighted moment fractions to positive, T-independent early DF amplitudes.
        tilt=np.array([mix*(1-wh),1-mix,mix*wh])
        bi=(t0*np.exp(a*scale[1]**2))**P*tilt*np.exp(-P*a*scale**2)
        common=bi.sum()**(1/P); w=bi/bi.sum()
        return common,w
    caps=lambda T:observed('capped','tau')*1e-6*np.exp(axis(T)*observed('capped','sigma')**2)
    def true(T,mix):
        common,w=functions(mix)
        return (w@(common*np.exp(axis(T)*scale**2))**P)**(1/P)
    mix=2*brentq(lambda v:true(90,v)-caps(90),0.,1.)
    common,w=functions(mix)
    examples=[]
    for t in (90,110,155,225,293):
        taus=common*np.exp(axis(t)*scale**2)
        u=t0*np.exp(axis(t)*scale[1]**2)
        if t in (155,293):assert np.isclose(true(t,mix),u)
        late_grid=(1.,10.,50.,105.,250.,1000.,10000.)
        for late in late_grid:
            early=1e-5 # ms, a ten-nanosecond reference on the idealized DF-only curve
            v,share,limit=effective(taus,w,early,late)
            c,_,tc=effective(np.array([caps(t)]),np.array([1.]),early,late)
            examples.append(dict(T=t,early_ms=early,late_ms=late,local_tau_ms=taus.tolist(),
                                 rare_late_fraction=share,apparent_bare_ms=v,asymptotic_bare_ms=limit,
                                 ratio_capped_bare=c/v,ratio_asymptotic=tc/limit,
                                 homogeneous_ratio=caps(t)/u))
    low=next(r for r in examples if r['T']==90)
    v=np.array(low['local_tau_ms'])
    def contrast(late):
        x=effective(v,w,1e-5,late)[0]
        c=effective(np.array([caps(90)]),np.array([1.]),1e-5,late)[0]
        return c/x-1.
    switch=brentq(contrast,1.,1e5)
    hh=low['rare_late_fraction']
    assert hh<.5 and contrast(1)>0 and contrast(1e5)<0
    return dict(early_slope=A,late_slope=2,early_weights=w.tolist(),
                local_common_prefactor_ns=common*1e6,interpolation_fraction=mix,
                finite_gate_crossing_ms_at_90K=switch,rows=examples)


if __name__=="__main__":
    (OUT/"tail-window.json").write_text(json.dumps(run(),indent=2,allow_nan=False)+"\n")
