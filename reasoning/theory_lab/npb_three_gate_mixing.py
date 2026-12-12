"""Feasible fixed bleedthrough in a synchronous three-gate loss-ratio test."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np
from scipy.optimize import linprog

from theory_lab.npb_early_contrast import strongest
from theory_lab.npb_gated_witness import History, quadrature
from theory_lab.npb_photon_balance import OUT, load_series, power_interp
from theory_lab.npb_step_flux import write_receipt


def feasible(t,q,f,e,k,ratio_drift=1.):
    # Variables are the three pure PH means and the nonnegative leak coefficient.
    unit=np.eye(3)
    lo,hi=1-e,1+e
    a,b=np.diff(t)
    slope=k*b/a
    matrix=np.vstack([np.c_[unit,f*lo/ratio_drift],
                      np.c_[-unit,-f*hi*ratio_drift],
                      [-1,1,0,0],[0,-1,1,0],[-slope,1+slope,-1,0]])
    sol=linprog(np.zeros(4),A_ub=matrix,b_ub=np.r_[hi*q,-lo*q,0.,0.,0.],
                bounds=(0,None),method='highs',options={'primal_feasibility_tolerance':1e-9})
    if sol.status not in (0,2):
        raise RuntimeError(sol.message)
    return sol.x if sol.success else None


def transition(fn,lower,upper):
    if fn(lower):
        return [lower,lower]
    if not fn(upper):
        return None
    for _ in range(32):
        mid=(lower+upper)/2
        if fn(mid):
            upper=mid
        else:
            lower=mid
    return [lower,upper]


def limits(t,q,f):
    precision=[]
    for d in (1.,1.02,1.05,1.10):
        for upper_B in (.90,1.10,1.50):
            bounds=transition(lambda e:feasible(t,q,f,e,max(1,upper_B),d) is not None,0.,.50)
            precision.append(dict(B_upper=upper_B,drift_factor=d,minimum_eps_bracket=bounds))
    bmin=[]
    for e in (0.,.01,.02,.03,.04,.05,.075,.10):
        bk=transition(lambda k:feasible(t,q,f,e,k) is not None,1.,1e4)
        bmin.append(dict(eps=e,minimum_loss_ratio_ceiling=bk))
    return dict(q=q.tolist(),f=f.tolist(),minimum_eps=precision,minimum_K=bmin)


def saved_case(t,variable):
    rec=json.loads((OUT/'marker-balance.json').read_text())
    if variable:
        v=rec['pure_variable_yield']
        k=v['kappa_per_ms']
        knots=np.asarray(v['knots_ms'])
        p,f=[np.array(v['coefficients'][ch]) for ch in ('PH','DF')]
        leak=0.
    else:
        v=rec['forward']['parameters']
        k=v['kappa_per_ms']
        knots=np.asarray(v['knots_ms'])
        f=np.array(v['shape_values'])
        leak=v['leak']
    history=History(knots,k)
    gate=history.gates(t)
    const,area,scale=np.hsplit(gate,[1,1+len(knots)])
    df=scale@f
    q=scale@p if variable else const[:,0]*v['B']+v['c']*area@f+leak*df
    times,weights=quadrature(t[0],1.1*t[-1],np.r_[knots,t,1.1*t])
    prob=np.clip((times[:,None]-t)/(.1*t),0,1)
    kernel=-np.diff(prob,axis=1)/np.diff(t)
    instantaneous=history.shape(times)@f*np.exp(-k*times)
    fluence=(weights*instantaneous)@kernel
    B=fluence[1]/fluence[0]
    eligible=feasible(t,q,df,0.,max(1.,B)) is not None
    if not variable:
        assert eligible
    return dict(name='zero_leak_variable' if variable else 'same_channel_pair',true_B=B,
                constant_candidate_passes_necessary_test=eligible,actual_leak=leak,
                true_middle_fraction=leak*df[1]/q[1],**limits(t,q,df))


def run():
    ph,df=load_series(85)
    v,_=strongest(ph[(ph[:,0]>=1)&(ph[:,0]<=2)])
    t,q=v.T
    proxy=power_interp(t,df)
    return dict(times_ms=t.tolist(),figure_based_design_point=limits(t,q,proxy),
                controls=[saved_case(t,b) for b in (False,True)])


if __name__=='__main__':
    write_receipt(OUT/'three-gate-mixing.json',run())
