"""One-sided conditional odds-ratio test for two doses with disjoint photon tags."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
from math import ceil

import numpy as np
from scipy.special import gammaln, logsumexp
from scipy.stats import binom, nchypergeom_fisher, norm

from theory_lab.npb_photon_balance import OUT
from theory_lab.npb_step_flux import write_receipt

W_MIN=.2138


def log_choose(n):
    x=np.arange(n+1)
    return gammaln(n+1)-gammaln(x+1)-gammaln(n-x+1)


def power(n_low,n_high,p_low,odds,odds_null):
    p_high=odds*p_low/(1-p_low+odds*p_low)
    lp_low=binom.logpmf(np.arange(n_low+1),n_low,p_low)
    lp_high=binom.logpmf(np.arange(n_high+1),n_high,p_high)
    lc_low,lc_high=log_choose(n_low),log_choose(n_high)
    mean=n_low*p_low+n_high*p_high
    radius=np.sqrt((n_low+n_high)*np.log(2e12)/2)
    probability=0.
    sample={}
    for total in range(max(0,int(mean-radius)),min(n_low+n_high,ceil(mean+radius))+1):
        x=np.arange(max(0,total-n_low),min(total,n_high)+1)
        weights=lc_high[x]+lc_low[total-x]+x*np.log(odds_null)
        null=np.exp(weights-logsumexp(weights))
        tail=np.cumsum(null[::-1])[::-1]
        safe=np.flatnonzero(tail<=.05-1e-12)
        if not len(safe):
            continue
        cut=safe[0]
        selected=x[cut:]
        probability+=sum(np.exp(lp_high[selected]+lp_low[total-selected]))
        if total==round(mean):
            independently=nchypergeom_fisher.sf(x[cut]-1,n_high+n_low,n_high,total,odds_null)
            assert abs(independently-tail[cut])<2e-8
            sample=dict(total_df=total,high_df_at_least=int(x[cut]),null_tail=tail[cut],
                        scipy_noncentral_hypergeometric_tail=independently)
    return dict(low_total=n_low,high_total=n_high,low_df_probability=p_low,
                high_df_probability=p_high,true_odds_ratio=odds,null_upper=odds_null,
                conservative_power=probability,omitted_probability_bound=1e-12,
                example_conditioned_margin=sample)


def plan(p,odds,drift):
    null=drift/W_MIN
    ph=odds*p/(1-p+odds*p)
    # Neyman allocation for the log odds ratio supplies a planning centre.
    vlow,vhigh=1/(p*(1-p)),1/(ph*(1-ph))
    share=np.sqrt(vlow)/(np.sqrt(vlow)+np.sqrt(vhigh))
    approx=(2*norm.ppf(.95)*(np.sqrt(vlow)+np.sqrt(vhigh))/np.log(odds/null))**2
    n=ceil(approx)
    while True:
        nl=round(n*share)
        result=power(nl,n-nl,p,odds,null)
        if result['conservative_power']>=.95:
            return dict(gain_drift_cap=drift,**result)
        n=ceil(n*1.025)


def run():
    plans=[plan(p,a,d) for p,a,d in ((.15,6,1),(.15,6,1.10),(.15,8,1),(.05,6,1),(.30,6,1))]
    kmc=json.loads((OUT/'dose-gate-model.json').read_text())
    projections=[]
    for row in kmc['paired_results']:
        if row['initial_fraction']!=.002 or not row['window'].startswith('first'):
            continue
        for w in (0.,.05,.10,W_MIN):
            a=row['intrinsic_amplification']
            m=a/(1+(a-1)*w)
            projections.append(dict(window=row['window'],rule=row['rule'],target_fraction=w,
                                    amplification_if_pure=a,observed_ratio=m))
    return dict(target_fraction_floor=W_MIN,conditional_alpha=.05,independent_photons=True,
                design_examples=plans,kmc_dilution=projections)


if __name__=='__main__':
    write_receipt(OUT/'dose-count-test.json',run())
