"""Endpoint intensity bound with imperfect source–detector matching in linear diffusion."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import itertools
import json

import numpy as np
from scipy.optimize import linprog

from quenching_bounds import ETL, Film, optical_constants, pump
from quenching_pilot import columns
from .electrode import OUT, VOLTAGE
from .voltage_test import area


def signed_bound(r,t,delta):
    # y in [0,1] is the endpoint resolvent eigenvalue relative to the initial resolvent.
    # Place the negative spectral mass at endpoints, then apply Jensen to positive mass.
    f=lambda y:y/((1-t)*y+t)
    stationary=np.sqrt(t)/(1+np.sqrt(t))
    negative_mean=np.clip((1+delta)*stationary-r,0,delta)
    return (1+delta)*f((r+negative_mean)/(1+delta))-negative_mean


def check_math():
    t=.37
    y=np.linspace(0,1,1501)
    f=y/((1-t)*y+t)
    errors=[]
    for r,delta in ((.1,.5),(.4,.2),(.85,.006)):
        # Positive/negative part each assigned its maximum total mass; common mass cancels.
        ones=np.ones_like(y);zeros=np.zeros_like(y)
        opt=linprog(np.r_[-f,f],A_eq=[np.r_[ones,zeros],np.r_[zeros,ones],np.r_[y,-y]],
                    b_eq=[1+delta,delta,r],bounds=(0,None),method="highs")
        assert opt.success
        errors.append(signed_bound(r,t,delta)+opt.fun)
    assert max(abs(np.array(errors)))<2e-6 and min(errors)>-1e-9
    H=np.array([[2.,-1.],[-1.,2.]])
    p=np.array([1.,.05])
    c=p[::-1]
    vals=[p@np.linalg.solve(H+x*np.eye(2),c) for x in (0,.5,1.)]
    harmonic=2/(1/vals[0]+1/vals[-1])
    assert vals[1]>harmonic
    return dict(signed_lp_gap=errors,unmatched_counterexample=vals,naive_limit=harmonic)


def main():
    film=Film()
    profiles=[pump(optical_constants()[405],405,45,ETL[0],film.x)]
    archived=columns("dETL-variation-heated-devices.csv")
    profiles.append(np.interp(film.x,np.linspace(0,10,len(archived[0])),archived[0]))
    ranges=[np.max(p/film.c)/np.min(p/film.c) for p in profiles]
    ratio=max(ranges)
    delta=(.5*(np.sqrt(ratio)+1/np.sqrt(ratio))-1)/2
    d=json.loads((VOLTAGE/"voltage-traces.json").read_bytes())
    curve=np.array(d["current"])
    nominal=json.loads((OUT/"electrode.json").read_bytes())["nominal_J0"]
    output=[]
    for base in (0.,20.,nominal):
        ordered=d["pl"]
        seg=np.array([area(curve,a["V"],b["V"])-base*(b["V"]-a["V"]) for a,b in zip(ordered,ordered[1:])])
        prefix=np.r_[np.zeros((1,2)),np.cumsum(seg,axis=0)]
        best={}
        triple=None
        for i,j,k in itertools.combinations(range(len(ordered)),3):
            a,b,c=[ordered[m] for m in (i,j,k)]
            left,right=prefix[j]-prefix[i],prefix[k]-prefix[j]
            weights=[left[0]/(left[0]+right[1]),left[1]/(left[1]+right[0])]
            tm=left.mean()/(left.mean()+right.mean())
            item=dict(V=[a['V'],b['V'],c['V']],center_charge=tm)
            for tag,ceil in (("unit",1.),("1.01",1.01),("free",None)):
                if ceil is None and (a["high"] is None or c["high"] is None):
                    continue
                ah=min(ceil or np.inf,a["high"] or np.inf)
                ch=min(ceil or np.inf,c["high"] or np.inf)
                # All actual endpoint ratios exceed the stationary y*, for every admissible t.
                assert c['low']/ah>(1+delta)*.5
                def upper(t):
                    return 1/((1-t)/((1+delta)*ah)+t/ch)
                gap=b["low"]-max(upper(t) for t in weights)
                mid_gap=b["low"]-upper(tm)
                item[tag]=dict(robust=gap,mid_current=mid_gap)
                if tag not in best or best[tag]["robust"]<gap:
                    best[tag]=dict(**item[tag],V=item["V"])
            if item['V']==[-2.2,-.2,2.2]:
                triple=item
        output.append(dict(J0=base,best=best,original_triple=triple))
    return dict(contrast=ranges,negative_mass_bound=delta,math=check_math(),runs=output)

if __name__=="__main__":
    result=main()
    (OUT/"harmonic-bound.json").write_text(json.dumps(result,indent=2)+"\n")
    print(result)
