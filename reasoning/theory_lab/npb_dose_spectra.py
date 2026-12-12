"""Sharp positive two-component spectra at doses with known relative mixing."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

from math import ceil, log

import numpy as np

from theory_lab.npb_photon_balance import OUT
from theory_lab.npb_step_flux import write_receipt


def endpoints(target,high,m):
    target,high=np.asarray(target),np.asarray(high)
    if m<=1 or any(abs(a.sum()-1)>1e-10 or min(a)<0 for a in (target,high)):
        raise ValueError('Expected two probability vectors and an increasing channel ratio')
    slope=(high-target)/(m-1)
    g=target-slope
    if min(g)<-1e-12:
        raise ValueError('The inferred pure PH spectrum is negative')
    lower=max(0.,max(np.divide(-slope,g,out=np.zeros_like(slope),where=g>1e-12)))
    upper=1/m
    if lower>upper+1e-10:
        raise ValueError('No physical line segment')
    cases=[]
    for w in (lower,upper):
        h=g+slope/w if w>0 else g.copy()
        assert min(h)>-1e-10 and max(abs((1-w)*g+w*h-target))<1e-10
        assert max(abs((1-m*w)*g+m*w*h-high))<1e-10
        cases.append(dict(w=w,df_spectrum=h.tolist()))
    return dict(M=m,target=target.tolist(),high=high.tolist(),pure_PH=g.tolist(),
                slope=slope.tolist(),lower=lower,upper=upper,extremizers=cases)


def red_delta(pt,ph,m):
    return (pt-ph)/(m*pt-ph)


def robust_limits(pt,ph,m,dp,dm,retention_cap):
    low=max(0.,red_delta(pt-dp,ph+dp,m+dm))
    high=min(1/(m-dm),red_delta(pt+dp,ph-dp,m-dm)/(1-retention_cap))
    return dict(target_red=pt,high_red=ph,absolute_p_error=dp,M=m,M_error=dm,
                relative_df_retention_cap=retention_cap,w_lower=low,w_upper=high)


def certify(pt,ph,m_min,u,target):
    a,b=1-(1-u)*target*m_min,1-(1-u)*target
    gap=b*ph-a*pt
    if gap<=0:
        return None
    # The deterministic ratio lower limit M_min has a separate calibration budget.
    z=2*log(20)*(abs(a)+abs(b))/gap**2
    return dict(M_lower=m_min,U=target,retention_cap=u,design_contrast=-gap,
                threshold=-gap/2,target_parent_count=ceil(z*abs(a)),
                high_parent_count=ceil(z*abs(b)),single_tail=.05)


if __name__=='__main__':
    base=endpoints([.49,.33,.18],[.45,.31,.24],4.)
    g,b=np.asarray(base['pure_PH']),np.asarray(base['slope'])
    holdout=g+2*b
    # Identical spectra at every dose are produced by a pure PH shape drifting as g+x*b.
    write_receipt(OUT/'dose-spectra.json',dict(exact=base,locked_intermediate_M=2.,
                  predicted_intermediate_p=holdout.tolist(),
                  drift_counterexample=dict(w=0.,pure_PH_at_target=base['target'],
                                            pure_PH_at_high=base['high'],at_intermediate=holdout.tolist()),
                  robust_examples=[robust_limits(.49,.45,4.,e,.10,u) for e in (.002,.005,.010)
                                   for u in (.20,.50)],certify_five_percent=certify(.49,.45,3.9,.20,.05)))
