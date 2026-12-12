"""Plan a joint three-gate test with a controlled false rejection probability."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import numpy as np
from scipy.stats import binom, norm

from theory_lab.npb_early_contrast import strongest
from theory_lab.npb_photon_balance import OUT, load_series
from theory_lab.npb_step_flux import write_receipt

ALPHA=.05
MISS=.05/3
G_LOW,G_HIGH,H_OVER_G=.495,.505,.2
B_DESIGN=.90


def single_plan(p0,p1):
    increasing=p1>p0
    small,large=sorted([p0,p1])
    risk_low,risk_high=(ALPHA,MISS) if increasing else (MISS,ALPHA)
    start=1
    while True:
        sizes=np.arange(start,2*start)
        cuts=binom.ppf(1-risk_low,sizes,small).astype(int)
        wrong_low=binom.sf(cuts,sizes,small)
        wrong_high=binom.cdf(cuts,sizes,large)
        possible=np.flatnonzero((wrong_high<=risk_high)&(wrong_low<=risk_low))
        if len(possible):
            j=possible[0]
            return dict(null_boundary=p0,design_probability=p1,n=int(sizes[j]),cutoff=int(cuts[j]),
                        reject='above' if increasing else 'at_or_below',
                        false_positive=wrong_low[j] if increasing else wrong_high[j],
                        miss_at_design=wrong_high[j] if increasing else wrong_low[j])
        start*=2


def approx(p0,p1):
    return ((norm.ppf(1-ALPHA)*np.sqrt(p0*(1-p0))+norm.ppf(1-MISS)*np.sqrt(p1*(1-p1)))/(p1-p0))**2


def optimize(q,t,span,eps,drift):
    # Scan only the design cutpoints, then freeze them and verify exact binomial tails.
    u,b0=np.meshgrid(np.arange(.028,.151,.002),np.arange(1.01,1.651,.01),indexing='ij')
    slope=np.maximum(1.,span*b0)*np.diff(t)[1]/np.diff(t)[0]
    middle=(1+slope)*(1-u)*(1-eps)
    end=(1+eps)*(slope*q[0]+q[2])
    p_ph=middle*q[1]/(middle*q[1]+end)
    p_color_null=G_HIGH*(1-(1-H_OVER_G)*u)
    p_df_null=b0/(drift+b0)
    p_df=B_DESIGN/(1+B_DESIGN)
    ok=(p_ph>.5)&(p_color_null<G_LOW)&(p_df_null>p_df)
    risk=np.where(ok,approx(.5,p_ph)+approx(p_color_null,G_LOW)+approx(p_df_null,p_df),np.inf)
    index=np.unravel_index(risk.argmin(),risk.shape)
    u0,bb,ss=float(u[index]),float(b0[index]),float(slope[index])
    exposure=np.array([ss*(1+eps),(1+ss)*(1-u0)*(1-eps),1+eps])
    accept=exposure/(.1*t)
    accept/=max(accept)
    plans=dict(PH_middle=single_plan(.5,p_ph[index]),
               DF_right=single_plan(p_df_null[index],p_df),
               red_in_middle_PH=single_plan(p_color_null[index],G_LOW))
    return dict(target_span=span,residual_per_PH_systematic=eps,
                DF_left_over_right_efficiency_upper=drift,red_g_range=[G_LOW,G_HIGH],h_over_g_cap=H_OVER_G,
                fixed_U=u0,fixed_B_upper=bb,PH_gate_acceptance=accept.tolist(),components=plans,
                total_accepted_if_separate=sum(v['n'] for v in plans.values()),
                joint_false_positive_upper=max(v['false_positive'] for v in plans.values()),
                joint_power_lower_at_design=1-sum(v['miss_at_design'] for v in plans.values()))


def run():
    p,_=load_series(85)
    points,_=strongest(p[(p[:,0]>=1)&(p[:,0]<=2)])
    t,q=points.T
    return dict(three_PH_design_values=q.tolist(),labels_ms=t.tolist(),design_B_detected=B_DESIGN,
                design_true_w=0.,size_budget=ALPHA,miss_budget_per_component=MISS,
                cases=[optimize(q,t,r,e,1.02) for r in (1.,1.5) for e in (.02,.05)])


if __name__=='__main__':
    write_receipt(OUT/'joint-assay.json',run())
