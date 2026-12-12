"""A three-PH-gate contrast and a directly measurable weighted DF photon ratio."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

from itertools import combinations

import numpy as np

from theory_lab.npb_photon_balance import OUT, integral, load_series
from theory_lab.npb_step_flux import write_receipt
from theory_lab.npb_subband import photon_plan


def strongest(ph):
    trials=[]
    for i,j,h in combinations(range(len(ph)),3):
        t,y=ph[[i,j,h]].T
        alpha=(t[2]-t[1])/(t[2]-t[0])
        chord=alpha*y[0]+(1-alpha)*y[2]
        trials.append(((y[1]-chord)/(y[1]+chord),[i,j,h]))
    eps,idx=max(trials)
    return ph[idx],eps


def rate_ratio(t,q,eps,u,clock_error):
    left,middle,right=q*[1+eps,(1-eps)*(1-u),1+eps]
    tlo,tm,thi=t*[1+clock_error,1-clock_error,1+clock_error]
    if not tlo<tm<thi or middle<=right:
        return 0.
    return (tm-tlo)/(thi-tm)*(middle-right)/(left-middle)


def bound_fraction(t,q,eps,flux_ratio):
    a,b=np.diff(t)
    allowed=max(1.,flux_ratio)*b/a
    upper=(allowed*q[0]+q[2])*(1+eps)/(1+allowed)
    return max(0.,1-upper/(q[1]*(1-eps)))


def gate_test(t,df,centered):
    low,high=(.95,1.05) if centered else (1.,1.10)
    start,stop=low*t,high*t
    df=df[(df[:,0]>=1)&(df[:,0]<=3)]
    cuts=np.unique(np.r_[start,stop,low*df[:,0],high*df[:,0]])
    def weights(times):
        cdf=np.clip((times[:,None]-start)/(stop-start),0.,1.)
        return -np.diff(cdf,axis=1)/np.diff(t)
    wt=weights(cuts)
    normalizer=1/max(wt.sum(axis=1))
    assert wt.min()>-1e-14 and abs((np.trapezoid(wt,cuts,axis=0)-(low+high)/2)).max()<1e-13
    mid=(cuts[1:]+cuts[:-1])/2
    w=weights(mid)
    blind=~np.any((mid[:,None]>=low*df[:,0])&(mid[:,None]<=high*df[:,0]),axis=1)
    candidates=np.flatnonzero(blind&(w[:,0]==0)&(w[:,1]>0))
    i=candidates[np.argmax(np.diff(cuts)[candidates])]
    approx=[integral(df,l,r)/(r-l) for l,r in zip(t,t[1:])]
    return dict(centered=centered,nominal_ms=t.tolist(),opens_ms=start.tolist(),closes_ms=stop.tolist(),
                gamma_ms=normalizer,zero_left_unmeasured_df_interval_ms=cuts[i:i+2].tolist(),
                gate_average_interpolated_ratio=approx[1]/approx[0],
                conditional_proxy_bounds=[(low/high)*approx[1]/approx[0],(high/low)*approx[1]/approx[0]])


def run():
    ph,df=load_series(85)
    early=ph[(ph[:,0]>=1)&(ph[:,0]<=2)]
    anchors,eps0=strongest(early)
    t,q=anchors.T
    reports=[]
    for eps in (0.,.02,.03,.05,.075,.10):
        for u in (0.,.05,.10):
            for d in (0.,.002,.01):
                ratio=rate_ratio(t,q,eps,u,d)
                reports.append(dict(eps=eps,middle_fraction_cap=u,independent_label_error=d,
                                    loss_ratio_lower=ratio,span_if_B_at_most_1p10=ratio/1.10 if ratio>1 else None))
    floor=rate_ratio(t,q,.05,.05,0.)
    designs=[]
    for goal in (1.,1.5):
        critical=floor/goal
        for b in (.80,.90,1.00):
            plan=photon_plan(b/(1+b),critical/(1+critical))
            designs.append(dict(goal_conversion_span=goal,assumed_true_B=b,
                                required_B_upper_below=critical,photon_plan=plan))
    return dict(available_early_PH_markers=early.tolist(),chosen_three=anchors.tolist(),
                relative_convexity_tolerance=eps0,selected_in_development=True,
                clean_loss_ratios=reports,gate_cases=[gate_test(t,df,v) for v in (False,True)],
                constant_yield_mandatory_middle_fraction=[
                    dict(eps=e,measured_B_upper=b,minimum_fraction=bound_fraction(t,q,e,b))
                    for e in (.02,.05,.10) for b in (.90,1.,1.10,1.5,2.)],
                weighted_DF_counts=designs)


if __name__=='__main__':
    write_receipt(OUT/'early-contrast.json',run())
