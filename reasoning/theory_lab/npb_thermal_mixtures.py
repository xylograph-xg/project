"""Three-temperature chord test and sharp two-gate extrapolation of positive thermal mixtures."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
import numpy as np
from scipy.optimize import linprog
from theory_lab.npb_film_response import KB,C
from theory_lab.npb_walks import OUT


def axis(T):
    return (C/(KB*np.asarray(T)))**2


def chord_tests(data):
    out=[]
    for thickness in (250,120,80,40,25,13):
        rows=[r for r in data if r['film_nm']==thickness]
        y=np.log([r['time_us'] for r in rows])
        values=[]
        for label in ('temperature','from_axis_K'):
            x=axis([r[label] for r in rows])
            weight=(x[1]-x[2])/(x[0]-x[2])
            residual=float(y[1]-weight*y[0]-(1-weight)*y[2])
            fit=np.polyfit(x,y,1)
            values.append(dict(axis=label,sigma_fit=np.sqrt(fit[0]),prefactor_ns=1000*np.exp(fit[1]),
                               middle_minus_chord_log=residual,relative_departure=np.expm1(residual),
                               min_symmetric_fraction_convex=np.tanh(max(0.,residual)/2),
                               min_symmetric_fraction_straight=np.tanh(abs(residual)/2)))
        out.append(dict(film_nm=thickness,tests=values))
    return out


def envelope(sa,sb,sig,ta,tb,tc):
    # Work under the (unknown) measure tilted by the observed time at ta.
    a,b,c=axis([ta,tb,tc])
    p=(c-a)/(b-a)
    if p<=1:
        raise ValueError("target must be beyond the anchor interval on the colder side")
    lo,hi,m=np.exp((b-a)*np.square([sa,sb,sig]))
    w=(m-lo)/(hi-lo)
    assert 0<=w<=1
    return dict(low=m**p,high=(1-w)*lo**p+w*hi**p,high_endpoint_weight_at_ta=w,p=p)


def witness():
    raw=json.loads((OUT/'npb-film-pairs.json').read_bytes())
    def obs(film,quantity):
        return next(r['marker'] for r in raw if r['nominal_nm']==13 and r['film']==film and r['panel']==quantity)
    sa,sb=30.,50.
    temps=[90,110,130,155,180,225,293]
    values={}
    for film in ('bare','capped'):
        s,t0=obs(film,'sigma'),obs(film,'tau')
        def model(t):return t0*np.exp(axis(t)*s*s)
        a,b=axis([293,155]);lo,hi,m=np.exp((b-a)*np.square([sa,sb,s]))
        w=(m-lo)/(hi-lo)
        ratio=lambda t:(1-w)*np.exp((axis(t)-a)*sa**2)+w*np.exp((axis(t)-a)*sb**2)
        values[film]={'sig':s,'times':{t:[model(t),model(293)*ratio(t)] for t in temps},
                      'upper_at_90':envelope(sa,sb,s,293,155,90),
                      'rare_fraction_293':w}
        # Check continuum extremal model against a grid linear program with exact anchors.
        grid=np.unique(np.r_[np.linspace(sa,sb,61),s])
        z=np.exp((b-a)*grid**2);objective=np.exp((axis(90)-a)*grid**2)
        args=dict(A_eq=np.array([np.ones(len(z)),z]),b_eq=[1,m],bounds=(0,None),method="highs")
        lower=linprog(objective/objective.max(),**args)
        upper=linprog(-objective/objective.max(),**args)
        assert lower.success and upper.success
        np.testing.assert_allclose([lower.fun*objective.max(),-upper.fun*objective.max()],
                                   [model(90)/model(293),ratio(90)],rtol=1e-7)
    # Continuous family between homogeneous and endpoint model. Choose minimal admixture
    # sufficient to flip the central predicted cap/bare ratio, then double it as a strict witness.
    bare=values['bare']['times'];cap=values['capped']['times']
    mix=2*(cap[90][0]-bare[90][0])/(bare[90][1]-bare[90][0])
    assert 0<mix<1
    rows=[]
    for t in temps:
        baseline,extreme=bare[t]
        perturbed=baseline+mix*(extreme-baseline)
        rows.append(dict(T=t,homogeneous_ratio=cap[t][0]/baseline,perturbed_ratio=cap[t][0]/perturbed,
                         bare_fractional_change=perturbed/baseline-1,
                         bare_time_ns=perturbed,capped_time_ns=cap[t][0]))
    assert rows[0]['perturbed_ratio']<1<rows[0]['homogeneous_ratio']
    # One common 3% prefactor adjustment lies inside the bare-film displayed intercept bar.
    # Compare both rivals with actual turn-time markers (not just the published parameter fits).
    observed=json.loads((OUT/'npb-bare-turnovers.json').read_bytes())
    checks=[]
    for m in observed:
        if m['film_nm']!=13:
            continue
        t=m['temperature']; row=next(q for q in rows if q['T']==t)
        checks.append(dict(T=t,baseline=1.03*bare[t][0]/(1000*m['time_us'])-1,
                           alternative=1.03*row['bare_time_ns']/(1000*m['time_us'])-1))
    assert max(abs(v[k]) for v in checks for k in ('baseline','alternative'))<.10
    return dict(sigma_support=[sa,sb],models=values,endpoint_mixture_fraction=mix,
                raw_three_temperatures=dict(common_prefactor_factor=1.03,residuals=checks),
                upper_site_fraction_in_weight_at_293K=mix*values['bare']['rare_fraction_293'],
                witness=rows)


if __name__=="__main__":
    data=json.loads((OUT/'npb-bare-turnovers.json').read_bytes())
    out=dict(chords=chord_tests(data),extrapolation=witness())
    (OUT/"thermal-mixtures.json").write_text(json.dumps(out,indent=2,allow_nan=False)+"\n")
