"""Robust red subband decisions with a partially contaminated spectral reference."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
from math import ceil, log

import numpy as np
from numpy.polynomial.legendre import leggauss
from scipy.stats import binom

from theory_lab.npb_photon_balance import OUT
from theory_lab.npb_step_flux import write_receipt
from theory_lab.npb_subband import photon_plan

FLOOR=.2138


def design(late,prompt,stop):
    lo=1.94
    cuts=np.linspace(lo,stop,round((stop-lo)*1000)+1)
    interior = [t[(t[:,0] > lo) & (t[:,0] < stop), 0] for t in (late, prompt)]
    knots = np.unique(np.concatenate([cuts, *interior]))
    # Ratio of positive linear functions on an interval has its min at an endpoint.
    edge_profiles=[np.interp(knots,*t.T) for t in (late,prompt)]
    ceiling=min(edge_profiles[0]/edge_profiles[1])
    z,weights=leggauss(8)
    widths=np.diff(knots)
    x=knots[:-1,None]+widths[:,None]*(1+z)/2
    a,b=[np.interp(x,*t.T) for t in (late,prompt)]
    cut_indices=knots.searchsorted(cuts)
    scenario=[]
    for j in (0,3):
        weight=widths[:,None]*weights*x**(-j)/2
        l,d=[np.r_[0.,np.cumsum(np.sum(q*weight,axis=1))][cut_indices] for q in (a,b)]
        h=d/d[-1]
        ref_limit=ceiling*d[-1]/l[-1]
        for s in (0.,ceiling):
            g=(l-s*d)/(l[-1]-s*d[-1])
            scenario.append((j,s,g,h,ref_limit))
    output=[]
    for metric in ('fixed_per_eV','uncertain_power_0_to_3'):
        subset=[v for v in scenario if v[0]==0 or metric!='fixed_per_eV']
        low=np.min([g for _,_,g,_,_ in subset],axis=0)
        upper=np.max([np.maximum(h,(1-FLOOR)*g+FLOOR*h) for _,_,g,h,_ in subset],axis=0)
        i=np.argmax(low-upper)
        gap=float(low[i]-upper[i])
        plan=None
        if gap>1e-10:
            # One-sided Hoeffding on either side of the midpoint, with integer tail verification.
            n=ceil(2*log(20)/gap**2)
            cutoff=int(binom.ppf(.95,n,upper[i]))
            plan=dict(sufficient_count=n,cutoff=cutoff,
                      false_high=binom.sf(cutoff,n,upper[i]),false_low=binom.cdf(cutoff,n,low[i]))
            assert max(plan['false_high'],plan['false_low'])<=.05+1e-10
        output.append(dict(metric=metric,max_gap=gap,red_cut_eV=cuts[i],
                           yield_floor=low[i],constant_ceiling=upper[i],plan=plan))
    return dict(parent_eV=[lo,stop],positive_scale_ceiling=ceiling,
                maximum_prompt_fraction_in_reference={str(j):v for j,_,_,_,v in scenario},
                designs=output)


def run():
    source=json.loads((OUT/'reference-spectrum.json').read_text())
    late,prompt=[np.asarray(source[k]) for k in ('mixed_late_eV_AU','prompt_eV_AU')]
    table=[]
    for cap in (.2,.3,.4,.5,.6):
        upper=.52*(1-(1-cap)*FLOOR)
        table.append(dict(h_over_g_cap=cap,p_upper=upper,p_lower=.48,
                          absolute_half_gap=(.48-upper)/2,plan=photon_plan(upper,.48)))
    return dict(raw_first_gate_fraction_floor=FLOOR,verified_g_range=[.48,.52],
                calibration_status='Design conditional on independent 85 K verification; no measured reference available.',
                strict_h_over_g_ceiling=1-(1-.48/.52)/FLOOR,calibration_cases=table,
                proxy_temperature_K=12,proxy_parent_results=[design(late,prompt,hi)
                                                             for hi in (2.36,2.42,2.50,2.65)])


if __name__=='__main__':
    write_receipt(OUT/'reference-uncertainty.json',run())
