"""Can an ordinary, recalibrated turnover mimic a nominal rare-domain model?"""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
from heapq import heappush,heappop
import numpy as np
from scipy.optimize import least_squares,minimize
from theory_lab.npb_gate_design import grid_data
from theory_lab.npb_tail_window import A,P
from theory_lab.npb_thermal_mixtures import axis
from theory_lab.npb_walks import OUT


def profile(gates,T,ktrue,kmax):
    time,Q,shape=grid_data(T,np.array(gates),.1,points=20)
    target=np.log(np.sum(shape[1]*Q*np.exp(-ktrue*time),axis=1))
    data=json.loads((OUT/'npb-film-pairs.json').read_bytes())
    sig,t0=[next(r for r in data if r['nominal_nm']==13 and r['panel']==s and r['film']=='bare')
            for s in ('sigma','tau')]
    lo,hi=[np.log(t0[r]*1e-6)+axis(T)*sig[r]**2 for r in ('lower','upper')]
    box=[(lo,hi),(0.,kmax)]
    def errors(params):
        ln_tau,k=params
        logf=np.log(np.sum(Q*time**-A*(1+time/np.exp(ln_tau))**-P*np.exp(-k*time),axis=1))
        return logf-target
    def radius(x):
        return np.ptp(errors(x))/2
    initial=[(lo+hi)/2,kmax/2]
    lsq=least_squares(lambda v:errors(v)[1:]-errors(v)[0],initial,
                      bounds=([lo,0],[hi,kmax]),gtol=1e-14,xtol=1e-14,ftol=1e-14)
    fit=minimize(radius,lsq.x,method='Nelder-Mead',bounds=box,
                 options={'xatol':1e-11,'fatol':1e-12,'maxiter':500})
    witness=fit.x
    upper=radius(witness)
    # The log intensity derivatives across gates lie in [0,p] and [-max(time),-min(time)].
    # Hence the half-range of errors is Lipschitz in the two parameters with constants below.
    lips=np.array([P/2,(np.ptp(time))/2])
    heap=[]
    def insert(l1,r1,l2,r2):
        nonlocal upper, witness
        center=[(l1+r1)/2,(l2+r2)/2]
        value=radius(center)
        if value < upper:
            upper, witness = value, center
        lower=max(0.,value-float(lips@np.array([r1-l1,r2-l2]))/2)
        if lower<=upper:heappush(heap,(lower,l1,r1,l2,r2))
    insert(lo,hi,0.,kmax)
    iterations=0
    while heap and upper-heap[0][0]>2.5e-5 and iterations<40000:
        lower,l1,r1,l2,r2=heappop(heap)
        if lips[0]*(r1-l1)>lips[1]*(r2-l2):
            m=(l1+r1)/2;insert(l1,m,l2,r2);insert(m,r1,l2,r2)
        else:
            m=(l2+r2)/2;insert(l1,r1,l2,m);insert(l1,r1,m,r2)
        iterations+=1
    lower=min(upper,heap[0][0]) if heap else upper
    return dict(T=T,gates=gates,kappa_true=ktrue,kmax=kmax,tau_bounds_ms=np.exp([lo,hi]).tolist(),
                witness_tau_ms=np.exp(witness[0]),witness_kappa=witness[1],
                min_log_error_bounds=[lower,upper],witness_max_log_error=upper,iterations=iterations,
                done=bool(upper-lower<=2.5e-5), target_gap=2.5e-5, active_boxes=len(heap))


if __name__=='__main__':
    output=[]
    for temp in (90,110):
        base=[.1,1.,250.] if temp==90 else [.1,15.,300.]
        extended=sorted(set(base+[1.,5.,30.,75.,150.]))
        for gates in (base,extended):
            for k in (0.,.5/243,1/243):
                output.append(profile(gates,temp,k,1/243))
    (OUT/'shape-profile.json').write_text(json.dumps(output,indent=2,allow_nan=False)+'\n')
