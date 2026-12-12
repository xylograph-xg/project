"""Sharp spectral upper bound and fixed-size contrast test using an impure rich reference."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
from math import ceil, log

from theory_lab.npb_photon_balance import OUT


def limit(p0, target, rich, baseline_cap=0.):
    if not 0<=rich< p0<=1 or not rich<=target<=p0 or not 0<=baseline_cap<1:
        raise ValueError("Ordered subband probabilities and bounded reference impurity required")
    relative=(p0-target)/(p0-rich)
    return baseline_cap+(1-baseline_cap)*relative


def contrast_plan(p0, target, rich, cap, baseline_cap, risk=.05):
    # H0: target fraction >=cap. The alternative here is one specified planning triple.
    a=(cap-baseline_cap)/(1-baseline_cap)
    change=a*(p0-rich)-(p0-target)
    if not 0<a<1 or change<=0:
        return None
    weights=[1-a,1,a]
    total=ceil(8*log(1/risk)/change**2)
    n=[ceil(total*w/2) for w in weights]
    variance_proxy=sum(w*w/q for w,q in zip(weights,n))
    return dict(boundary_ratio=a,contrast_gap=change,deterministic_equal_half_width=change/2,
                photons_per_group=n,total_photons=sum(n),
                conditional_risk_bound=__import__('math').exp(-change**2/(2*variance_proxy)))


def run():
    p0,t,h=.50,.49,.30
    cases=[]
    for eta in (0.,.02):
        cases.append(dict(baseline_cap=eta,target_upper=limit(p0,t,h,eta),
                          to_certify_10_percent=contrast_plan(p0,t,h,.10,eta)))
    # Sharp examples: g=p0 at clean baseline; D probability equals the rich readout
    # for a pure rich reference, or falls further when the rich mixture is impure.
    known_g=p0
    equal_readouts=[]
    for wh in (.4,1.):
        spectrum=known_g-(p0-h)/wh
        wt=(p0-t)/(p0-h)*wh
        y=[(1-w)*known_g+w*spectrum for w in (0.,wt,wh)]
        assert min(y)>=0 and max(abs(a-b) for a,b in zip(y,[p0,t,h]))<1e-12
        equal_readouts.append(dict(rich_fraction=wh,target_fraction=wt,df_subband=spectrum))
    # Reversing the color of pure PH between conditions can reproduce apparent mixing with no DF leakage.
    return dict(design_only=True,subband_probabilities=[p0,t,h],cases=cases,sharp_examples=equal_readouts,
                drifting_reference_counterexample=dict(target_fraction=.30,df_retention=.3,
                                                       target_ph_retention=(t-.3*.30)/.70))


if __name__=='__main__':
    (OUT/'mixture-reference.json').write_text(json.dumps(run(),indent=2,allow_nan=False)+'\n')
